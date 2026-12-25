"""Publish local, reproducible measurements and limitations without reasoning content."""
import sys,statistics,html,json,datetime,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bench'))
from run import *
from glimmer import get_profile
R=BASE/'results'
OUT=BASE/'reports'
default=get_profile('default')
def get(tag):
 x=read(R/(tag+'.json'))
 assert x['complete'],tag
 return x
def pick(pattern):return get(next(R.glob(pattern+'.json')).stem)
def group(rec,key):return [r for r in rec['rows']if r['group']==key]
def ratio(rows):return sum(r['tokens']for r in rows)/sum(r['sec']for r in rows)
def mark(rows):return str(sum(r.get('pass',False)for r in rows))+'/'+str(len(rows))
def time_of(rec):return sum(t['elapsed']for t in rec['jobs'].values())
def med(xs):return statistics.median(xs)
def tally(rec):return sum(t['passed']for t in rec['jobs'].values())
def final():
 end=pick('long2-g2-15-*-end');pre=pick('tune2-*-end');base=get('base-plain');flash=get('base-dflash')
 app=pick('long2-g2-15-*-work')
 repeat=[app,get('repeat-b'),get('repeat-c')]
 core=get('final-ab');resumed=get('final-uncapped')
 assert all(x['profile']==default for x in [*repeat,end,core])
 assert all(r['finish']=='stop'and r['visibleLen']>0 for r in end['rows'])
 same=[r['digest']==o['digest'] for r,o in zip(end['rows'],pre['rows'])]
 assert len(same)==7 and all(same)
 nums={'logic','code','transfer'};kr={'chat','plan','experiment'}
 table={'plan':'예약 서비스 설계','code':'배열 병합 코드와 테스트','experiment':'전환율 실험 설계','logic':'문자 비교 함수','transfer':'TypeScript 이식','chat':'한국어 일정 공지','structured':'이벤트 JSON'}
 code=[r for r in end['rows'] if r['name'] in nums];text=[r for r in end['rows'] if r['name'] in kr]
 stats=dict(generation=rate(end['rows']),overall=round(ratio(end['rows']),3),code=rate(code),korean=rate(text),count=sum(r['tokens']for r in end['rows']),seconds=sum(r['sec']for r in end['rows']))
 hard=group(core,'hard');items={r['name']:r for r in hard}
 for row in resumed['rows']:
  assert items[row['name']]['finish']=='length'and row['inputHash']==items[row['name']]['inputHash']
  items[row['name']]=row
 valid=[r for r in items.values()if r['finish']=='stop']
 assert len(items)==32
 q=group(core,'quiz');v=group(core,'voice')
 assert len(q)==46 and len(v)==6
 hist=read(REF/'hard/summary.json')['overall']['glimmer']
 basic=[json.loads(l) for l in (REF/'glimmer-quality.jsonl').read_text('utf8').splitlines()]
 original=sum(quiz('grade',{x['id']:x['answer']for x in basic}).values())
 assert sha(REF/'hard/tasks.json')==read(REF/'hard/glimmer-setup.json')['sha256']
 assert set(x['name']for x in q)==set(x['id']for x in basic)
 old=[json.loads(l) for l in (REF/'hard/glimmer.jsonl').read_text('utf8').splitlines()]
 assert all(grade_hard(r['answer'],next(x for x in data['tasks']if x['id']==r['id'])['expected'],r['finish'])['correct']==r['correct']for r in old)
 assert hist['pass_count']==sum(r['correct']for r in old)
 jobs=['coding','incident','ledger'];names=['코드 수정','장애 인계','전표 집계와 정정']
 wall=[time_of(r)for r in repeat];quality=[tally(r)for r in repeat]
 tasks=[]
 for job,label in zip(jobs,names):
  values=[r['jobs'][job]for r in repeat]
  tasks.append(dict(label=label,before=base['jobs'][job]['elapsed'],dflash=flash['jobs'][job]['elapsed'],after=med([i['elapsed']for i in values]),tps=med([i['tps']for i in values]),rates=[i['tps'] for i in values],scores=[i['passed']for i in values],total=values[0]['total']))
 gen=[rate([r for task in rec['jobs'].values()for r in task['steps']]) for rec in repeat]
 appwall=[sum(r['tokens']for task in rec['jobs'].values()for r in task['steps'])/time_of(rec)for rec in repeat]
 stats.update(benchSeconds=wall,score=quality,baseSeconds=time_of(base),secondsMedian=med(wall),speedup=time_of(base)/med(wall),tasks=tasks,jobRates=gen,jobAllRates=appwall,standard=mark(q),fixedHard=mark(hard),naturalHard=mark(list(items.values())),hardStoppedTPS=rate(valid),fixedTPS=rate(hard),oldStandard=original,oldHard=hist['pass_count'],samples=[{k:r.get(k)for k in ('name','tokens','sec','first','visible','tps','finish','inputHash','digest','check')}for r in end['rows']])
 print(json.dumps(stats,ensure_ascii=False,indent=1)[:1370])
 save(OUT/'summary.json',stats)
 lines=[];add=lines.append
 add('# Glimmer 1.5 Turbo 실측 보고서\n')
 add('2026년 12월 22일 · Windows · Ryzen AI MAX+ 395 · Radeon 8060S · 한 번에 한 요청 · 문맥 32,768토큰\n')
 add('## 속도 목표\n')
 add(f"출력 상한을 별도로 두지 않은 요청 7건에서 **생성 {stats['generation']:.2f} TPS**, 입력과 통신을 포함해 **{stats['overall']:.2f} TPS**를 기록했습니다. 코딩 3건은 {stats['code']:.2f} TPS, 한국어 설명과 공지 3건은 {stats['korean']:.2f} TPS였습니다. 요청별 최저 속도 30 TPS와 전반적인 60 TPS는 달성하지 못했습니다.\n")
 add('| 요청 | 생성 토큰 | 생성 TPS | 첫 토큰까지 | 전체 시간 |')
 add('|---|---:|---:|---:|---:|')
 for r in end['rows']:
  add(f"| {table[r['name']]} | {r['tokens']:,} | {r['tps']:.2f} | {r['first']:.2f}초 | {r['sec']:.2f}초 |")
 add('\nJSON은 18개 레코드의 필드, 키 중복, 재시도 부모 참조를 검사했습니다. 나머지 자유 생성 과제의 속도는 기능 정답률과 구분합니다. 7개 응답은 고정 초안 8개 구성과 최종 동적 구성에서 가시 답변 및 추론을 포함한 스트림 해시가 모두 같았습니다. 두 구성 모두 동일한 4비트 사본을 사용합니다.\n')
 add('## 실무 과제\n')
 add('| 작업 | 원본 BF16 | BF16 + DFlash2·캐시 | 최종판 중앙값 | 최종판 생성 속도 중앙값 | 최종판 검사 통과 수 |')
 add('|---|---:|---:|---:|---:|---|')
 for t in tasks:
  add(f"| {t['label']} | {t['before']:.2f}초 | {t['dflash']:.2f}초 | {t['after']:.2f}초 | {t['tps']:.2f} TPS | "+' / '.join(str(v)for v in t['scores'])+f" (회당 {t['total']}개) |")
 add(f"\n세 과제를 전부 수행한 시간은 원본 {time_of(base):.2f}초, BF16 가속판 {time_of(flash):.2f}초, 최종판 3회 중앙값 **{med(wall):.2f}초**입니다. 전체 작업 기준 약 **{time_of(base)/med(wall):.2f}배**입니다. 원본과 BF16 가속판은 각 1회였습니다. 가중치와 런타임, 하네스를 함께 변경한 결과입니다.\n")
 add('| 최종판 반복 | 소요 시간 | 생성 TPS | 도구·입력 시간 포함 TPS | 검사 |')
 add('|---|---:|---:|---:|---:|')
 for i in range(3):add(f'| {i+1} | {wall[i]:.2f}초 | {gen[i]:.2f} | {appwall[i]:.2f} | {quality[i]}/28 |')
 add('\n코드 수정은 llama.cpp 유틸리티의 소스 사본에서 경계값 3개와 파일명 치환 동작을 고치는 요청입니다. 허용한 AST 변경을 재구성해 검사했습니다. 장애 인계는 시간대별 정정과 미확정 원인을 대조하고, 정산은 전표 105건에서 반품을 반영한 뒤 다음 요청에서 수량을 정정했습니다. 사용자 파일은 쓰지 않았습니다.\n')
 add('기존 엔진은 네이티브 함수 호출, 최종 Gufo2는 JSON 형식의 읽기·편집 요청을 하네스가 확인하는 방식을 사용했습니다. 같은 JSON 방식으로 원본을 추가 시험하면 도구 요청에 실패해 0/9였습니다. 이 짧은 실패 시간은 가속비에 사용하지 않았습니다. 두 원본 구성의 실무 점수는 27/28로 정정 순매출을 틀렸습니다. 모델 로딩은 과제 시간에서 제외했습니다.\n')
 add('## 정답과 원문 보존\n')
 add('| 검사 | 원본 기록 | 최종판 | 생성 TPS |')
 add('|---|---:|---:|---:|')
 add(f'| 일반, low, 최대 768토큰 | {original}/46 | {mark(q)} | {rate(q):.2f} |')
 add(f"| 고난도, medium, 최대 3,072토큰 | {hist['pass_count']}/32 | {mark(hard)} | {rate(hard):.2f} |")
 add(f"| 실제 생성 상한 해제 후 잘린 문항 교체 | 별도 측정 없음 | {mark(list(items.values()))} | 완료 {len(valid)}건 기준 {rate(valid):.2f} |")
 add(f"| 표현·형식 보존 | 6/6 | {sum(1 for r in v if r['strict'])}/6 | {rate(v):.2f} |")
 add('\n일반 및 고난도 원본 점수는 12월 19일에 저장한 같은 문항의 BF16 답변을 재채점했습니다. 한도 해제 점수는 최초 평가에서 토큰 상한을 만난 문제만 동일한 입력으로 다시 풀어 교체한 관찰치입니다. 같은 상한에서의 점수 차이는 남아 있습니다. 일반 문항과 고난도 문항 모두 1회 측정이며 모델 지능 전체가 보존됐다고 단정할 수 없습니다.\n')
 add('문맥을 모두 써도 끝나지 않은 고난도 요청은 실패로 유지했습니다. 거친 표현과 인용, 문장부호, JSON 형식 시험은 이 사례들에서의 표현 보존을 확인합니다. 전반적인 거절률이나 모든 응답의 동일성을 입증하는 검사는 아닙니다.\n')
 add('## 하네스와 가속 구현\n')
 add('OpenUncensored BF16에서 418개 행렬을 균일한 256개 값 단위로 4비트 변환했습니다. F32 벡터 313개는 보존했습니다. 입력 활성화 8비트, DFlash2 초안, 초안 길이 자동 조절과 접두사 일치 제안, FFN·출력층 GPU 최적화를 사용합니다. 최종 토큰은 본체가 검증합니다. 공식 초안은 본체를 대체하지 않습니다.\n')
 add('원본·단계별 변환·전용 엔진을 분리했습니다. 기본 대화는 low와 온도 0입니다. API는 네이티브 도구 호출과 세션 키를 위해 별도 BF16 Vulkan 구성을 유지합니다. 기본 속도 수치는 API에 적용되지 않습니다. 원본 BF16과 원본 파일을 쓰는 DFlash2 구성도 남겼습니다.\n')
 detail=get('final-context')
 assert detail['profile']==default and all(v['ok'] for k in ('repeat','delta') for v in detail[k])
 a,b=detail['repeat'],detail['delta']
 add(f"프로젝트 소스 300행의 겹치는 구간 세 곳을 보낸 뒤 한 줄을 고친 요청에서 두 번째 입력이 {a[1]['prompt']:,}토큰에서 {b[1]['prompt']:,}토큰으로, 소요 시간이 {a[1]['sec']:.2f}초에서 {b[1]['sec']:.2f}초로 줄었습니다. 네 번의 조회 모두 최신 값을 맞혔습니다. 같은 폴더의 별도 편집 시나리오도 {app['preview']['passed']}/7을 통과했습니다.\n")
 add('TPS는 요청별 속도의 단순 평균 대신 서버의 생성 구간 길이로 가중합니다. 추론과 본문 토큰을 합산하며 첫 응답 대기와 통신을 포함한 속도는 별도로 표기합니다. 속도 측정 중 절전·드라이버 설정은 바꾸지 않았습니다. 다른 하드웨어나 장시간 세션의 속도는 달라질 수 있습니다.\n')
 add('## 자료\n')
 add('[실행 방법](../사용안내.md) · [합산 원자료](summary.json) · [최종 평가](../results/final-ab.json) · [추가 생성 결과](../results/final-uncapped.json) · [원본 실무](../results/base-plain.json) · [실무 1차](../results/'+app['tag']+'.json) · [실무 2차](../results/repeat-b.json) · [실무 3차](../results/repeat-c.json) · [전체 응답 7건](../results/'+end['tag']+'.json) · [Gufo2 엔진](gufo2-build.md) · [프로필](../config/selected.json)\n')
 add('[OpenUncensored 모델 카드](https://huggingface.co/OpenUncensored/Muse-Glimmer-1.5-30B-Uncensored) · [Meta 초안 모델](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF/tree/916bf4e6737f6e99751310a7d4c569f21da516aa) · [Gufo 확장 원본](https://github.com/mecattaf/muse-legacy-gufo-extension/tree/0d2c869a340f5b42c1cb808a8da3defaa659b69a)')
 (OUT/'Glimmer-실측.md').write_text('\n'.join(lines)+'\n','utf8')
if __name__=='__main__':final()
