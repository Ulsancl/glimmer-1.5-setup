"""Summarize explicitly enabled Gufo2 round counters. Never emit token IDs."""
from pathlib import Path
import re,sys,statistics,collections
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from glimmer import BASE,save

pattern=re.compile(rb'gufo2\.round requested=(\d+) proposed=(\d+) accepted=(\d+) emitted=(\d+) draft_ms=(\d+\.\d+) verify_ms=(\d+\.\d+) copy=([01])')

def summary(rows):
    requested,proposed,accepted,emitted,draft,verify,copy=map(sum,zip(*rows))
    times=[row[4]+row[5]for row in rows]
    return dict(rounds=len(rows),drafted=requested,proposed=proposed,accepted=accepted,
                emitted=emitted,copy_rounds=copy,accepted_per_round=round(accepted/len(rows),3),
                tokens_per_round=round(emitted/len(rows),3),draft_mean_ms=round(draft/len(rows),3),
                verification_mean_ms=round(verify/len(rows),3),
                round_median_ms=round(statistics.median(times),3),
                ms_per_emitted_token=round((draft+verify)/emitted,3)if emitted else None)

def analyze(file, baseline_ms=None):
    if not file.is_file() or file.is_symlink() or file.resolve().parent!=(BASE/'logs').resolve():
        raise ValueError('Expected a Gufo2 log in the project logs folder')
    rows=[];by_width=collections.defaultdict(list)
    with file.open('rb') as f:
        for line in f:
            match=pattern.search(line)
            if not match:continue
            a,b,c,d,e,g,h=match.groups()
            row=(int(a),int(b),int(c),int(d),float(e),float(g),int(h))
            if not (0<=row[2]<=row[1]<=row[0]<=15 and row[3]<=row[1]+1):raise ValueError('Counter mismatch')
            rows.append(row)
            by_width[(int(a),int(b),int(h))].append(row)
    if not rows:raise ValueError('No Gufo2 round counters in '+file.name)
    result=dict(aggregate=summary(rows),widths=[dict(cap=k[0],verified=k[1],copy=bool(k[2]),**summary(v))for k,v in sorted(by_width.items())])
    if baseline_ms is not None:
        from tools.glimmer_cpu import DraftPolicy
        policy=DraftPolicy(baseline_ms)
        choices=collections.Counter()
        for _,proposed,accepted,emitted,draft,verify,copied in rows:
            if copied or not emitted:continue
            depth=policy.next_depth()
            choices[depth]+=1
            if depth:policy.observe(proposed,accepted,emitted,draft,verify)
        result['cpu_policy_replay']={'baseline_ms':baseline_ms,'suggested_depth_counts':dict(choices)}
    save(BASE/'reports'/('gufo2-trace-'+file.stem+'.json'),result)
    print(file.name,result['aggregate'])

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-ms',type=float,help='같은 조건에서 초안 없이 측정한 토큰당 밀리초')
    parser.add_argument('logs',nargs='+')
    args=parser.parse_args()
    for name in args.logs:
        analyze(BASE/'logs'/Path(name).name,args.baseline_ms)
