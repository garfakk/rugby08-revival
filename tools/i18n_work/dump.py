import json,sys
keys=list(json.load(open('frozen_keys.json')))
def esc(s): return s.replace('\\','\\\\').replace('\n','\\n').replace('\t','\\t')
a,b=int(sys.argv[1]),int(sys.argv[2])
for i in range(a,min(b,len(keys))): print(f"{i}\t{esc(keys[i])}")
