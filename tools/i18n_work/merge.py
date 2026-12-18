import json,glob,re,sys
keys=list(json.load(open('frozen_keys.json')))
def unesc(s): return re.sub(r'\\(.)', lambda m: {'n':'\n','t':'\t','\\':'\\'}.get(m.group(1), '\\'+m.group(1)), s)
out={'fr':{},'it':{},'es':{}}; bad=0
for f in sorted(glob.glob('tr/*.txt')):
    for ln,line in enumerate(open(f,encoding='utf-8')):
        line=line.rstrip('\n')
        if not line.strip(): continue
        parts=line.split('¦')
        i=int(parts[0]); k=keys[i]
        if len(parts)==2 and parts[1]=='=':
            for l in out: out[l][k]=k
            continue
        if len(parts)!=4: print('BAD',f,ln,line[:80]); bad+=1; continue
        for l,v in zip(('fr','it','es'),parts[1:]):
            v=unesc(v)
            if v=='=': v=k
            lead=k[:len(k)-len(k.lstrip())]; trail=k[len(k.rstrip()):]
            v=lead+v.strip()+trail if v.strip() else v
            out[l][k]=v
missing=[i for i,k in enumerate(keys) if k not in out['fr']]
print('done',len(out['fr']),'missing',len(missing),missing[:20],'bad',bad)
# placeholder check
for l in out:
    for k,v in out[l].items():
        if not set(re.findall(r'\{\d+\}',v))<=set(re.findall(r'\{\d+\}',k)): print('PH',l,repr(k)[:60],repr(v)[:60])
if '--write' in sys.argv:
    for l in out:
        json.dump(dict(sorted(out[l].items())),open(f'/home/thomas/dev/rugby08-revival/src/assets/i18n/{l}.json','w',encoding='utf-8'),ensure_ascii=False,indent=0)
