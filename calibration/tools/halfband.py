# Design of the 55-tap Kaiser halfband used by calibration/proto/src/halfband.rs
# (prints the response and the Q15 taps). Pure Python, no dependencies.
import math
def i0(x):
    s=1.0; t=1.0; k=1
    while t>1e-17*s:
        t*= (x/2/k)**2; s+=t; k+=1
    return s
N=55; M=(N-1)//2; A=72.0
beta=0.1102*(A-8.7)
h=[]
for n in range(-M,M+1):
    s = 0.5 if n==0 else math.sin(math.pi*n/2)/(math.pi*n)
    w = i0(beta*math.sqrt(1-(n/M)**2))/i0(beta)
    h.append(s*w)
# exact halfband: even taps (except center) zero
for i,n in enumerate(range(-M,M+1)):
    if n!=0 and n%2==0: h[i]=0.0
S=1<<15
q=[round(x*S) for x in h]
# force DC gain exactly 2^15 by adjusting center
q[M]+= S-sum(q)
def resp(c,f,fs=48000):
    re=sum(c[i]*math.cos(2*math.pi*f/fs*(i-M)) for i in range(N))
    return abs(re)/S
for f in [0,1000,5000,8000,10000,11000,12000,13000,14000,15000,18000,24000]:
    r=resp(q,f); print(f, "%.6f"%r, "%.1f dB"%(20*math.log10(max(r,1e-12))))
nz=[(n,q[i]) for i,n in enumerate(range(-M,M+1)) if q[i]!=0 and n<=0]
print("nonzero taps (n<=0):", nz)
print("sum abs", sum(abs(x) for x in q)/S)
