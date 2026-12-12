"""Fit margin corrections only from immutable pregame forecasts and complete finals.

The correction is trained on earlier games and checked on later, separately
saved games. This is a validation gate, not a future coverage guarantee.

Each game is tested in one 112-game window, and a window is fitted once, from the
ledger and final bytes read on that call. The saved attempt is the window's
verdict from then on: a final revised afterwards (most are, within the hour, with
no score change) changes neither the verdict nor the evidence it is bound to.

Samples pool every saved distribution of one calibration family, the margin
method and settlement (``margins.CALIBRATION_FAMILY``), whatever model key
produced it. The refined model key carries the runner package digest and so
changes with every deploy; keyed on it, no window ever filled. Each sample
records its own model key for audit, and the validation gate on later games
still decides whether a pooled correction is installed.
"""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
from statistics import fmean
from zoneinfo import ZoneInfo

from .data import _NextDataParser
from .full_boxscore_sources import validate_complete_official_final
from .margins import METHOD as BASE_METHOD, SETTLEMENT, SUPPORT, _pmf, _sha, calibration_family
from .schedule import atomic_json
from .validation import parse_time,validate_history


METHOD='prospective_margin_location_scale_v1'
MIN_TRAIN=64
MIN_TRAIN_DAYS=8
MIN_VALIDATION=32
WINDOW_GAMES=112
EASTERN=ZoneInfo('America/New_York')
MAX_BRIER_REGRESSION=.01
SCALE_MIN=.7
SCALE_MAX=1.4
BIAS_MAX=8.


def _finite(value,positive=False):
    return (not isinstance(value,bool) and isinstance(value,(int,float))
            and math.isfinite(value) and (value>0 if positive else True))


def _empty():
    return dict(samples=[],counts=dict(live_runs=0,model_runs=0,selected_games=0,
        matched_games=0),exclusions={},errors=[])


def _verified_final_source(root,game_id,rows):
    """Require the archived official page and matching player/team provenance."""
    url=f'https://www.nba.com/game/{game_id}/box-score'
    played=[r for r in rows if r['status']=='played']
    digests={r.get('source_sha256') for r in played}
    if len(digests)!=1 or not re.fullmatch('[0-9a-f]{64}',next(iter(digests)) or ''):
        raise ValueError('Final lacks one official source digest')
    digest=next(iter(digests))
    source=root/'raw'/(digest+'.html')
    metadata=root/'raw'/(digest+'.provenance.json')
    if not source.exists() or not metadata.exists():
        raise FileNotFoundError('Original official box page is unavailable')
    raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=digest:
        raise ValueError('Official box page hash differs')
    meta=json.loads(metadata.read_text())
    if meta.get('source_url')!=url or meta.get('sha256')!=digest:
        raise ValueError('Official box archive metadata differs')
    retrieved=parse_time(meta['retrieved_at'])
    if not parse_time(rows[0]['game_time'])<retrieved:
        raise ValueError('Archived NBA page was captured before tipoff')
    parser=_NextDataParser()
    try:
        parser.feed(raw.decode('utf-8'))
        official=json.loads(''.join(parser.parts))['props']['pageProps']['game']
        if (official['gameId']!=game_id or official['gameStatus']!=3
                or parse_time(official['gameTimeUTC'])!=parse_time(rows[0]['game_time'])
                or official['period']!=rows[0]['game_period']):
            raise ValueError('Archived NBA final game identity differs')
        for side in ('home','away'):
            team=official[side+'Team']
            tid=str(team['teamId'])
            if (tid not in {r['team_id'] for r in rows}
                    or team['score']!=sum(r['pts'] for r in rows if r['team_id']==tid)):
                raise ValueError('Archived NBA final team score differs')
        if str(official['homeTeam']['teamId'])==str(official['awayTeam']['teamId']):
            raise ValueError('Archived NBA final matchup is invalid')
    except (KeyError,TypeError,UnicodeDecodeError,AttributeError,json.JSONDecodeError) as exc:
        raise ValueError(f'Archived NBA final page cannot be decoded: {exc}') from exc
    for row in rows:
        provenance=row.get('source_provenance',{}).get('nba_full_boxscore',{})
        team_provenance=row.get('team_boxscore_provenance',{})
        direct_official=(row.get('source_url')==url and row.get('source_sha256')==digest)
        team_source_valid=(
            (team_provenance.get('source_url')==url and team_provenance.get('source_sha256')==digest
             and team_provenance.get('game_id')==game_id and team_provenance.get('team_id')==row['team_id'])
            if team_provenance else direct_official)
        if ((row['status']=='played' and (row.get('source_url')!=url or row.get('source_sha256')!=digest))
                or (row['status']!='played' and (row['pts']!=0 or row['minutes']!=0))
                or provenance.get('source_url')!=url or provenance.get('sha256')!=digest
                or not parse_time(row['game_time'])<parse_time(provenance['retrieved_at'])<=parse_time(row['known_at'])
                or not team_source_valid
                or retrieved>parse_time(row['known_at'])):
            raise ValueError('Player/team official final provenance differs')
    for team in {r['team_id'] for r in rows}:
        members=[r for r in rows if r['team_id']==team]
        boxes=[r.get('team_boxscore') for r in members]
        if not isinstance(boxes[0],dict) or any(b!=boxes[0] for b in boxes):
            raise ValueError('Official team box is incomplete or inconsistent')
        if boxes[0].get('pts')!=sum(r['pts'] for r in members):
            raise ValueError('Official team and player final points differ')
    return digest


_CAUGHT=(KeyError,ValueError,TypeError,OverflowError,AttributeError)


def run_ops(parsed):
    """What one live league run contributes once its creation is before the cutoff, as ordered operations.

    ``parsed`` is a ``derived_cache.Parsed`` row. ``count``/``exclude`` add one to a
    counter, ``item`` offers a game's saved distribution to the selection, ``error``
    ends the run with its reason: the order collect_margin_samples meets them in.
    """
    row=parsed.row
    try:
        created=parse_time(row['created_at'])
    except _CAUGHT as exc:
        return dict(time_error=str(exc))
    ops=[]
    try:
        if any(parsed.digest(k)!=row[k+'_sha256'] for k in ('snapshot','forecast')):
            raise ValueError('Immutable run hash differs')
        forecast=parsed.forecast()
        if not isinstance(forecast.get('model_key'),str) or not forecast['model_key']:
            if forecast.get('margin_forecasts'):
                raise ValueError('Run with margin distributions lacks a model key')
            ops.append(['exclude','unkeyed_run'])  # runs before model keys existed carry no margin distribution
            return dict(time_error=None,ops=ops)
        if forecast.get('margin_forecasts'):
            ops.append(['count','model_runs'])
        snapshot=parsed.snapshot()
        if not parse_time(row['as_of'])==parse_time(forecast['as_of'])==parse_time(snapshot['as_of'])<=created:
            raise ValueError('Run observation chronology differs')
        if forecast['season']!=snapshot['season']:
            raise ValueError('Season identity differs')
        games=snapshot['games']
        distributions=forecast.get('margin_forecasts',[])
        if not isinstance(games,list) or not isinstance(distributions,list):
            raise ValueError('Game or margin list is malformed')
        for game in games:
            gid=game['game_id']
            start=parse_time(game['start_time'])
            if created>=start:
                ops.append(['exclude','not_pregame'])
                continue
            if game.get('season_type')!='Regular Season':
                continue
            if not gid.startswith('002') or len(gid)!=10 or not gid.isdigit():
                raise ValueError('Invalid NBA game ID')
            candidates=[d for d in distributions if d.get('game_id')==gid]
            if len(candidates)>1:
                raise ValueError('Duplicate saved margin distribution')
            ops.append(['item',gid,dict(game=game,distribution=candidates[0] if candidates else None,
                season=snapshot['season'],run_id=row['run_id'],created_at=row['created_at'],
                forecast_sha256=row['forecast_sha256'],model_key=forecast['model_key'],
                parameters=((snapshot.get('model_enhancements') or {}).get('margin_inputs') or {}).get('parameters'))])
    except _CAUGHT as exc:
        ops.append(['error',str(exc)])
    return dict(time_error=None,ops=ops)


def collect_margin_samples(directory,family,as_of,*,direct=False):
    """Select each game's latest pregame run of the calibration family before opening a single final file.

    Each run's contribution (``run_ops``) is read from the derived sidecar, which
    opens the ledger read-only and extracts each run once in its lifetime; a final
    page verified once is not parsed again while its final file and archived page
    files are unchanged. ``direct`` (a promotion) reads and verifies every run's
    bytes and every final page on this call instead, as the collection always did.
    """
    from contextlib import closing
    from .derived_cache import direct_rows,open_cache
    cutoff=parse_time(as_of)
    root=Path(directory)
    result=_empty()
    if not isinstance(family,str) or not family:
        raise ValueError('Calibration family is required')
    db=root/'forecast.sqlite'
    if not db.exists():
        return result
    if direct:
        return _collect(root,family,cutoff,result,direct_rows(db,'margin'),None)
    with closing(open_cache(db)) as cache:
        return _collect(root,family,cutoff,result,cache.rows('margin'),cache)


def _collect(root,family,cutoff,result,runs,cache):
    chosen={}
    counts=Counter(result['counts'])
    excluded=Counter()
    for run in runs:
        if run['mode']!='live' or run['scope']!='league':
            continue
        counts['live_runs']+=1
        ops=run['value']
        if ops['time_error'] is not None:
            result['errors'].append(dict(run_id=run['run_id'],reason=ops['time_error']))
            continue
        created=parse_time(run['created_at'])
        if created>cutoff:
            excluded['future_run']+=1
            continue
        for op in ops['ops']:
            if op[0]=='count':
                counts[op[1]]+=1
            elif op[0]=='exclude':
                excluded[op[1]]+=1
            elif op[0]=='item':
                rank=(created,run['insertion_order'])
                if op[1] not in chosen or rank>chosen[op[1]][0]:
                    chosen[op[1]]=(rank,op[2])
            else:
                result['errors'].append(dict(run_id=run['run_id'],reason=op[1]))
    return _finish(root,family,cutoff,result,chosen,counts,excluded,cache)


def _archive_identity(root,rows):
    """The archived official page and provenance files a final names, as they are on disk now (inode, size, mtime), or None."""
    try:
        digests={r.get('source_sha256') for r in rows if r['status']=='played'}
    except (KeyError,TypeError,AttributeError):
        return None
    digest=next(iter(digests)) if len(digests)==1 else None
    if not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest):
        return None
    parts=[]
    for name in (digest+'.html',digest+'.provenance.json'):
        try:
            stat=(root/'raw'/name).stat()
        except OSError:
            return None
        parts.append(f'{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}')
    return '|'.join(parts)


def _verified_final_source_once(cache,root,game_id,rows,raw_sha256):
    """``_verified_final_source``; a success is kept per final file's bytes and the archived files as they are on disk.

    A failure is never kept, so a page repaired later (``files.archive_bytes``) is
    verified again; any rewrite of the archived page or its provenance changes its
    inode, size or mtime and so the key. Without a sidecar every call verifies.
    """
    identity=_archive_identity(root,rows) if cache is not None else None
    if identity is None:
        return _verified_final_source(root,game_id,rows)
    key=f'{game_id}|{raw_sha256}|{identity}'
    saved=cache.get('final_source',key)
    if saved is not None:
        return saved[0]
    digest=_verified_final_source(root,game_id,rows)
    cache.put('final_source',key,digest)
    return digest


def _finish(root,family,cutoff,result,chosen,counts,excluded,cache=None):
    counts['selected_games']=len(chosen)
    for gid,(_,item) in sorted(chosen.items()):
        game=item['game']
        d=item['distribution']
        if not isinstance(d,dict) or d.get('status')!='estimated':
            excluded['latest_margin_unavailable']+=1
            continue
        if calibration_family(d.get('method'),d.get('settlement'),item['parameters'])!=family:
            excluded['other_family']+=1  # another margin method, settlement or parameter set
            continue
        try:
            if (d.get('model_key')!=item['model_key'] or any(d.get(k)!=game[k] for k in ('game_id','home_team_id','away_team_id'))
                    or d.get('calibration_status') not in ('uncalibrated','prospective_validated')):
                raise ValueError('Saved margin identity differs')
            if d.get('pmf_sha256')!=_sha(d['pmf']):
                raise ValueError('Saved margin mass hash differs')
            if not math.isclose(math.fsum(r['probability'] for r in d['pmf']),1.,rel_tol=0.,abs_tol=1e-10):
                raise ValueError('Saved margin mass is incomplete')
            mean=d.get('uncalibrated_mean_margin',d.get('mean_margin'))
            sd=d.get('uncalibrated_standard_deviation',d.get('standard_deviation'))
            if not _finite(mean) or not _finite(sd,positive=True):
                raise ValueError('Invalid raw margin location or scale')
            path=root/'finals'/(gid+'.json')
            if not path.exists():
                excluded['missing_final']+=1
                continue
            raw=path.read_bytes()
            rows=json.loads(raw)
            validate_history(rows)
            if any(parse_time(r['known_at'])>cutoff for r in rows):
                excluded['future_known_final']+=1
                continue
            try:
                validate_complete_official_final(rows)
            except ValueError:
                excluded['incomplete_final']+=1
                continue
            try:
                _verified_final_source_once(cache,root,gid,rows,hashlib.sha256(raw).hexdigest())
            except FileNotFoundError:
                excluded['unverified_final_source']+=1
                continue
            if ({r['team_id'] for r in rows}!={game['home_team_id'],game['away_team_id']}
                    or any(r['game_id']!=gid or r['season']!=item['season']
                           or parse_time(r['game_time'])!=parse_time(game['start_time'])
                           for r in rows)):
                raise ValueError('Final game, team, season, time or known-at identity differs')
            known=max((r['known_at'] for r in rows),key=parse_time)
            if parse_time(known)<=parse_time(game['start_time']):
                raise ValueError('Final was known before tipoff')
            scores={t:sum(r['pts'] for r in rows if r['team_id']==t)
                    for t in (game['home_team_id'],game['away_team_id'])}
            actual=scores[game['home_team_id']]-scores[game['away_team_id']]
            if actual==0:
                raise ValueError('Final score cannot be tied')
            result['samples'].append(dict(game_id=gid,margin_family=family,model_key=item['model_key'],
                home_team_id=game['home_team_id'],away_team_id=game['away_team_id'],
                game_time=game['start_time'],forecast_created_at=item['created_at'],
                actual_known_at=known,base_mean_margin=mean,base_standard_deviation=sd,
                actual_home_margin=actual,run_id=item['run_id'],
                forecast_sha256=item['forecast_sha256'],actuals_sha256=hashlib.sha256(raw).hexdigest()))
        except (KeyError,ValueError,TypeError,OverflowError,AttributeError) as exc:
            excluded['invalid_margin_or_final']+=1
            result['errors'].append(dict(game_id=gid,reason=str(exc)))
    result['samples'].sort(key=lambda r:(parse_time(r['game_time']),r['game_id']))
    counts['matched_games']=len(result['samples'])
    result.update(counts=dict(counts),exclusions=dict(excluded))
    return result


def _score(rows,bias,scale):
    brier=[]
    ranked=[]
    for row in rows:
        location=row['base_mean_margin']+bias
        sd=row['base_standard_deviation']*scale
        if abs(location)+3*sd>=SUPPORT:
            raise ValueError('Calibrated mass exceeds supported range')
        pmf=_pmf(location,sd)
        actual=row['actual_home_margin']
        win=math.fsum(r['probability'] for r in pmf if r['margin']>0)
        brier.append((win-(actual>0))**2)
        cdf=0.
        errors=[]
        mass={r['margin']:r['probability'] for r in pmf}
        for k in range(-SUPPORT,SUPPORT):
            cdf+=mass.get(k,0.)
            errors.append((cdf-(actual<=k))**2)
        ranked.append(math.fsum(errors))
    return dict(home_win_brier=fmean(brier),ranked_probability_score=fmean(ranked))


def _fit_window(rows,family,as_of):
    """Replay one fixed, nonoverlapping 112-game attempt from its exact samples."""
    value=dict(status='not_ready',reason='invalid_evidence_window')
    if not isinstance(rows,list) or len(rows)!=WINDOW_GAMES:
        return value
    try:
        cutoff=parse_time(as_of)
        ids=set()
        previous=None
        for row in rows:
            gid=row['game_id']
            game=parse_time(row['game_time'])
            forecast=parse_time(row['forecast_created_at'])
            known=parse_time(row['actual_known_at'])
            if (row['margin_family']!=family or not isinstance(row['model_key'],str) or not row['model_key']
                    or gid in ids or not re.fullmatch(r'002\d{7}',gid)
                    or not forecast<game<known<=cutoff or (previous is not None and game<previous)
                    or row['home_team_id']==row['away_team_id']
                    or type(row['actual_home_margin']) is not int or row['actual_home_margin']==0
                    or not _finite(row['base_mean_margin']) or not _finite(row['base_standard_deviation'],positive=True)
                    or any(not re.fullmatch('[0-9a-f]{64}',row[k]) for k in ('forecast_sha256','actuals_sha256'))):
                return value
            ids.add(gid)
            previous=game
        def day(row):
            return parse_time(row['game_time']).astimezone(EASTERN).date()
        boundary=None
        for index in range(MIN_TRAIN,WINDOW_GAMES-MIN_VALIDATION+1):
            if day(rows[index-1])>=day(rows[index]):
                continue
            if len({day(r) for r in rows[:index]})<MIN_TRAIN_DAYS:
                continue
            latest_train=max((r['actual_known_at'] for r in rows[:index]),key=parse_time)
            first_validation=min((r['forecast_created_at'] for r in rows[index:]),key=parse_time)
            if parse_time(latest_train)<parse_time(first_validation):
                boundary=index
                break
        if boundary is None:
            return dict(status='not_ready',reason='no_chronologically_separate_validation_window')
        train,validation=rows[:boundary],rows[boundary:]
        days={day(r) for r in train}
        latest=max((r['actual_known_at'] for r in train),key=parse_time)
        first=min((r['forecast_created_at'] for r in validation),key=parse_time)
        if parse_time(latest)>=parse_time(first):
            return dict(status='not_ready',reason='training_final_after_validation_forecast')
        residuals=[r['actual_home_margin']-r['base_mean_margin'] for r in train]
        weight=len(train)/(len(train)+40.)
        bias=max(-BIAS_MAX,min(BIAS_MAX,fmean(residuals)*weight))
        normalized=[(e-bias)/r['base_standard_deviation'] for e,r in zip(residuals,train)]
        scale=max(SCALE_MIN,min(SCALE_MAX,1.+(math.sqrt(fmean(z*z for z in normalized))-1.)*weight))
        result=dict(training_games=len(train),training_days=len(days),validation_games=len(validation),
            training_latest_actual_known_at=latest,validation_first_forecast_created_at=first,
            training_last_game_time=train[-1]['game_time'],validation_first_game_time=validation[0]['game_time'],
            location_bias=bias,scale_factor=scale,evidence_sha256=_sha(rows),
            training_source_sha256=_sha(train),validation_source_sha256=_sha(validation))
        try:
            baseline=_score(validation,0.,1.)
            candidate=_score(validation,bias,scale)
        except ValueError:
            return dict(status='not_ready',reason='validation_outside_support',**result)
        result['validation_metrics']=dict(baseline_home_win_brier=baseline['home_win_brier'],
            candidate_home_win_brier=candidate['home_win_brier'],
            baseline_ranked_probability_score=baseline['ranked_probability_score'],
            candidate_ranked_probability_score=candidate['ranked_probability_score'],
            selection='Frozen later games in one fixed 112-game window; promotion gate, not untouched future performance.')
        if (candidate['ranked_probability_score']>baseline['ranked_probability_score']
                or candidate['home_win_brier']>baseline['home_win_brier']+MAX_BRIER_REGRESSION):
            return dict(status='not_ready',reason='did_not_improve_later_games',**result)
        return dict(status='ready',reason=None,**result)
    except (KeyError,TypeError,ValueError,OverflowError,ZeroDivisionError):
        return value


def validate_margin_calibration(artifact,family,as_of):
    """Recompute fitted values and proper scores from frozen evidence bytes."""
    if not isinstance(artifact,dict):
        return False
    try:
        if (artifact['schema_version']!=1 or artifact['status']!='ready'
                or artifact['method']!=METHOD or artifact['margin_family']!=family
                or type(artifact['window_index']) is not int or artifact['window_index']<0
                or parse_time(artifact['training_cutoff'])>parse_time(as_of)):
            return False
        rows=artifact['evidence_samples']
        expected=_fit_window(rows,family,artifact['training_cutoff'])
        if expected['status']!='ready':
            return False
        return all(artifact.get(k)==v for k,v in expected.items())
    except (KeyError,TypeError,ValueError,OverflowError):
        return False


def saved_attempts(directory,family):
    """The family's saved window attempts in index order, the folder they are in, and the next free index.

    Every ``<index>.json`` counts, also past a gap: before 2026-12-11 a window was
    saved under its position among all samples, which could skip an index.
    """
    root=Path(directory)/'margin-calibration-attempts'/hashlib.sha256(family.encode()).hexdigest()
    indexes=sorted(int(p.stem) for p in root.glob('*.json') if p.stem.isdigit()) if root.is_dir() else []
    saved=[json.loads((root/(str(index)+'.json')).read_text()) for index in indexes]
    return saved,root,(indexes[-1]+1 if indexes else 0)


def _untested(rows,saved):
    tested={r['game_id'] for attempt in saved for r in attempt['evidence_samples']}
    return [r for r in rows if r['game_id'] not in tested]


def fit_prospective_margin(directory,family,as_of):
    """Fit each fixed window once; a game is never tested twice and a window never retested.

    The sidecar collection says when 112 games no earlier attempt holds have a
    final. That window is then collected again from the ledger and final bytes,
    read and verified on this call, fitted, and saved: the saved attempt is what
    an activation installs and what every later call returns, whatever happens to
    its finals afterwards. The direct read must find the same 112 games the
    sidecar did; if it does not (a final revised after ``as_of`` while the ledger
    was read drops out of it, a final for an earlier game arrives) nothing is
    saved and the next call tries again, so the timing of a write never decides
    which games a window holds.
    """
    parse_time(as_of)
    collection=collect_margin_samples(directory,family,as_of)
    rows=collection['samples']
    result=dict(schema_version=1,status='not_ready',reason='insufficient_games',
        method=METHOD,margin_family=family,model_keys=sorted({r['model_key'] for r in rows}),
        training_cutoff=as_of,sample_count=len(rows),
        minimum_training_games=MIN_TRAIN,minimum_training_days=MIN_TRAIN_DAYS,
        minimum_validation_games=MIN_VALIDATION,training_games=0,training_days=0,
        validation_games=0,location_bias=None,scale_factor=None,evidence_sha256=None,
        collection_counts=collection['counts'],collection_exclusions=collection['exclusions'],
        collection_errors=collection['errors'],validation_metrics=None,
        caveat='Prospective saved-game validation is finite and cannot guarantee future coverage.')
    if collection['errors']:
        result['reason']='collection_errors'
        return result
    saved,root,index=saved_attempts(directory,family)
    expected=_untested(rows,saved)[:WINDOW_GAMES]
    if len(expected)<WINDOW_GAMES:
        return saved[-1] if saved else result
    direct=collect_margin_samples(directory,family,as_of,direct=True)
    result.update(sample_count=len(direct['samples']),collection_counts=direct['counts'],
        collection_exclusions=direct['exclusions'],collection_errors=direct['errors'])
    if direct['errors']:
        result['reason']='collection_errors'
        return result
    window=_untested(direct['samples'],saved)[:WINDOW_GAMES]
    if [r['game_id'] for r in window]!=[r['game_id'] for r in expected]:
        result['reason']='window_differs_on_direct_read'
        return result
    result.update(window_index=index,evidence_samples=window,model_keys=sorted({r['model_key'] for r in window}))
    result.update(_fit_window(window,family,as_of))
    atomic_json(root/(str(index)+'.json'),result)
    return result
