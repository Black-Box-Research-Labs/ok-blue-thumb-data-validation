# Historical November 10, 2026 analysis reference. Not a completed Draft 11 reproduction.
# Some legacy comparisons require older files not included in the Draft 11 inputs.
# The contractor determines what to reuse; the Draft 11 manuscript governs acceptance.
from pathlib import Path
import pandas as pd, numpy as np, ast, hashlib, json
R=Path(__file__).resolve().parents[3]; O=R/'review/2026-11-10/precision_audit'
tree=ast.parse((R/'scripts/objective2_precision.py').read_text()); constants={}
for n in tree.body:
 if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id in ['RANGE_REPLICATES','VALID_RANGES','RB_PARAM_COLS']:
  constants[n.targets[0].id]=ast.literal_eval(n.value)
a=pd.read_csv(R/'data/raw/arcgis_volunteer_all_params.csv',low_memory=False); q=pd.read_excel(R/'data/raw/qa_rotating_basin_4.4-3.5.xlsx')
rows=[]; allpairs=[]
def stats(g):
 d=(g.r1-g.r2).abs(); m=(g.r1+g.r2)/2; cv=d/np.sqrt(2)/m*100
 return dict(N=len(g),N_sites=g.Site.nunique(),date_min=str(g.Date.min()),date_max=str(g.Date.max()),mean_abs_diff=d.mean(),median_abs_diff=d.median(),q75_abs_diff=d.quantile(.75),q95_abs_diff=d.quantile(.95),pct_exact=d.eq(0).mean()*100,cv_N=int((m>0).sum()),mean_CV=cv[m>0].mean(),median_CV=cv[m>0].median(),zero_mean_pairs=int((m==0).sum()))
for p,(rf,specs) in constants['RANGE_REPLICATES'].items():
 parts=[]
 for label,c1,c2 in specs:
  x=pd.to_numeric(a[c1],errors='coerce'); y=pd.to_numeric(a[c2],errors='coerce'); lo,hi=constants['VALID_RANGES'][p]; ok=x.between(lo,hi)&y.between(lo,hi)
  if rf:ok &= a[rf].eq(label)
  g=pd.DataFrame(dict(r1=x[ok],r2=y[ok],Site=a.loc[ok,'WBIDName'],Date=a.loc[ok,'day'],Range=label,source_row=a.index[ok]))
  nz=(g.r1-g.r2).abs(); modes=nz[nz>0].round(6).mode(); step=modes.iloc[0] if len(modes) else np.nan;g['step']=step
  parts.append(g)
  rows.append(dict(Program='BT',Parameter=p,Kind='within_visit',Range=label,step=step,pct_within_step=100*((g.r1-g.r2).abs()<=step+1e-10).mean(),**stats(g)))
 g=pd.concat(parts);g['Program']='BT';g['Parameter']=p;g['Kind']='within_visit';allpairs.append(g)
 rows.append(dict(Program='BT',Parameter=p,Kind='within_visit',Range='ALL',pct_within_step=100*((g.r1-g.r2).abs()<=g.step+1e-10).mean(),**stats(g)))
meta=q.groupby('SAMPLEID').agg(Site=('WBID','first'),Date=('DateActivityStart','first'))
for col,p in constants['RB_PARAM_COLS'].items():
 piv=q.pivot_table(index='SAMPLEID',columns='Type',values=col,aggfunc='first')
 for kind in ['Field Duplicate','Field Replicate']:
  if kind not in piv: continue
  g=piv[['Routine Sample',kind]].dropna().rename(columns={'Routine Sample':'r1',kind:'r2'}).join(meta);lo,hi=constants['VALID_RANGES'][p]
  raw=len(g);g=g[g.r1.between(lo,hi)&g.r2.between(lo,hi)]
  rows.append(dict(Program='RB',Parameter=p,Kind=kind,Range='ALL',complete_before_range_filter=raw,**stats(g)))
  g['Program']='RB';g['Parameter']=p;g['Kind']=kind;allpairs.append(g.reset_index())
pairs=pd.concat(allpairs,ignore_index=True);pd.DataFrame(rows).to_csv(O/'summary.csv',index=False);pairs.to_csv(O/'retained_pairs.csv',index=False)
site=[]
for (prog,p,k,s),g in pairs.groupby(['Program','Parameter','Kind','Site']):site.append(dict(Program=prog,Parameter=p,Kind=k,Site=s,**stats(g)))
pd.DataFrame(site).to_csv(O/'within_site_summary.csv',index=False)
legacy=pd.read_csv(R/'data/raw/arcgis_volunteer_chloride.csv');legacy=legacy.dropna(subset=['chloridetest3','chloridetest5','Chloride_Low1_Final']);d=abs(legacy.chloridetest3-legacy.chloridetest5)*5
print('LEGACY recomputed',len(d),d.mean(),100*d.eq(0).mean(),100*d.le(5).mean())
print(pd.DataFrame(rows).to_string(index=False))
files=['scripts/objective2_precision.py','scripts/phase2_lme_analysis.py','data/raw/arcgis_volunteer_all_params.csv','data/raw/arcgis_volunteer_chloride.csv','data/raw/qa_rotating_basin_4.4-3.5.xlsx','data/outputs/phase2_lme/replicate_diffs.csv']
(O/'provenance.json').write_text(json.dumps({f:hashlib.sha256((R/f).read_bytes()).hexdigest() for f in files},indent=2))
