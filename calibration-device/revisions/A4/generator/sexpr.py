"""Small lossless-token S-expression helper for KiCad review/instance edits.
Quoted versus bare atoms are retained. No coordinate rounding is performed.
"""
import json
import re
class A(str): pass
RX=re.compile(r'"(?:\\.|[^"\\])*"|[()]|[^\s()]+')
def parse(s):
 stack=[]; root=None
 for t in RX.findall(s):
  if t=='(':
   a=[]
   if stack:stack[-1].append(a)
   stack.append(a)
  elif t==')':
   a=stack.pop()
   if not stack:root=a
  else:
   if t.startswith('"'):
    v=json.loads(t)
   else:v=A(t)
   stack[-1].append(v)
 if stack or root is None:raise ValueError('unbalanced expression')
 return root
def dump(x):
 if isinstance(x,list):return '('+' '.join(dump(a) for a in x)+')'
 if isinstance(x,A):return str(x)
 return json.dumps(str(x),ensure_ascii=False)
def child(x,key):return next((v for v in x if isinstance(v,list) and v and v[0]==key),None)
def children(x,key):return [v for v in x if isinstance(v,list) and v and v[0]==key]
