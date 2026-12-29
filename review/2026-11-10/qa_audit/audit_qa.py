# Historical November 10, 2026 analysis reference. Not a completed Draft 11 reproduction.
# Some legacy comparisons require older files not included in the Draft 11 inputs.
# The contractor determines what to reuse; the Draft 11 manuscript governs acceptance.
from pathlib import Path
import json,re,hashlib,ast
import numpy as np
import pandas as pd
R=Path(__file__).resolve().parents[3]; O=Path(__file__).parent
sources=['data/chloride QA data for Miguel.xlsx','data/raw/kim_qa_results.xlsx','data/raw/qa_rotating_basin_4.4-3.5.xlsx','data/raw/arcgis_volunteer_all_params.csv','paper/main.tex','paper/main_v2.tex','docs/bluethumb_qa_framing_outline_redlined_2026-10-06.docx']
(O/'source_hashes.json').write_text(json.dumps({s:hashlib.sha256((R/s).read_bytes()).hexdigest() for s in sources},indent=2))
# Independent parsing, preserve the workbook's stated nominal targets.
records=[]; dropped=[]; headers=[]
x=pd.ExcelFile(R/sources[0])
for s in x.sheet_names:
 d=x.parse(s); h=' | '.join(str(c) for c in d.columns)
 headers.append({'sheet':s,'header':h})
 col=next(c for c in d.columns if str(c).strip().lower() in ('chloride','cl','cl mg/l','mg/l chloride'))
 v=pd.to_numeric(d[col],errors='coerce')
 if s=='Spr 2013':
  dropped.append({'parameter':'Chloride','session':s,'reason':'documented preparation QC failure','numeric_n':int(v.notna().sum())});continue
 k=float(re.search(r'(?:=|result of)\s*([\d.]+)\s*mg/L',h,re.I).group(1))
 for i, val in v.items():
  if pd.notna(val):records.append(dict(parameter='Chloride',session=s,row=int(i)+2,known=k,reading=float(val),error=float(val-k),kit='High range' if k>100 or re.search('high range',h,re.I) else 'Low range'))
a=pd.DataFrame(records); a.to_csv(O/'chloride_readings.csv',index=False)
a.groupby(['session','known','kit']).agg(n=('error','size'),mean_error=('error','mean'),median_error=('error','median'),sd_error=('error','std')).to_csv(O/'chloride_by_session.csv')
a.groupby('kit').agg(n=('error','size'),sessions=('session','nunique'),mean_error=('error','mean'),median_error=('error','median'),sd_error=('error','std')).to_csv(O/'chloride_by_range.csv')
# Read existing explicit column mapping, but independently include zeros and separate prior session exclusion.
tree=ast.parse((R/'scripts/objective1_accuracy.py').read_text()); meta=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='SESSION_META' for t in n.targets))
x=pd.ExcelFile(R/sources[1]); rows=[]
for m in meta:
 d=x.parse(m['sheet']); v=pd.to_numeric(d[m['col']],errors='coerce')
 for i,val in v.items():
  if pd.notna(val):rows.append(dict(parameter=m['param'],session=m['sheet'],row=int(i)+2,known=m['known'],reading=float(val),error=float(val-m['known']),excluded_session=m['exclude'],excluded_prior_positive_filter=bool(val<=0)))
b=pd.DataFrame(rows);b.to_csv(O/'other_qa_readings.csv',index=False)
for label,sub in [('prior_policy',b[(~b.excluded_session)&(b.reading>0)]),('retain_zero',b[~b.excluded_session]),('all_sessions_retain_zero',b)]:
 sub.groupby('parameter').agg(n=('error','size'),sessions=('session','nunique'),mean_error=('error','mean'),median_error=('error','median'),sd_error=('error','std')).to_csv(O/f'{label}_summary.csv')
 sub.groupby(['parameter','session','known']).agg(n=('error','size'),mean_error=('error','mean'),median_error=('error','median'),sd_error=('error','std')).to_csv(O/f'{label}_sessions.csv')
# Sensitivity to excluding OP 2020 versus retaining it, and to inconsistent recipe arithmetic.
op=b[b.parameter=='OP'].copy();op['recipe_target']=op.known;op.loc[op.session=='Spr 2019-OP','recipe_target']=3.33*25/1000
print('CHLORIDE RANGE\n',pd.read_csv(O/'chloride_by_range.csv').to_string(index=False))
print('OTHER PRIOR\n',pd.read_csv(O/'prior_policy_summary.csv').to_string(index=False))
print('OTHER RETAIN ZERO\n',pd.read_csv(O/'retain_zero_summary.csv').to_string(index=False))
print('OTHER ALL\n',pd.read_csv(O/'all_sessions_retain_zero_summary.csv').to_string(index=False))
print('OP recipe instead of stated .088; exclude2020', (op[~op.excluded_session].reading-op[~op.excluded_session].recipe_target).mean())
print('SPRING2013 excluded',dropped)
(O/'chloride_header_provenance.json').write_text(json.dumps(headers,indent=2))
(O/'exclusion_audit.json').write_text(json.dumps(dropped,indent=2))
assert len(a)==867 and a.session.nunique()==13
assert (a.groupby('session').error.mean()>0).all()
prior=pd.read_csv(R/'data/outputs/objective1_chloride_qa/qa_readings.csv')
assert np.allclose(sorted(a.error), sorted(prior.Difference))
assert abs(a[a.kit=='Low range'].error.mean()-5.318)<0.0005
assert len(b[(b.parameter=='OP')&~b.excluded_session])==382
print('PASS: independent chloride and other QA aggregation assertions')
