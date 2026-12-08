#include <math.h>
#include <stddef.h>
#include <stdlib.h>

/* Factor the response into SS + amplitude*SN + amplitude^2*NN, so all
 * three SNRs share lag interpolation. Storage is float32; arithmetic and
 * accumulation are double. No fast-math. */
static int curve(const float *c,int length,int extent,double t,double *v,double *g) {
    if(!isfinite(t) || fabs(t)>extent-2) return 1;
    int k=(int)floor(t); double f=t-k; k+=extent+2;
    if(k<1 || k+2>=length) return 2;
    double p0=c[k-1],p1=c[k],p2=c[k+1],p3=c[k+2];
    double a=p2-p0,b=2*p0-5*p1+4*p2-p3,d=3*(p1-p2)+p3-p0;
    *v=p1+.5*f*(a+f*(b+f*d)); *g=.5*(a+2*f*b+3*f*f*d);return 0;
}

static int response(const double *pu,const double *pv,const double *u,const double *v,
                    const float *c,int length,int extent,double scale,double *s,double *jac) {
    double a0[8]={0},a1u[8]={0},a1v[8]={0},a2v[8]={0};
    s[0]=s[1]=s[2]=0.;int pair=0;
    for(int i=0;i<8;i++) for(int j=i+1;j<8;j++,pair++) {
        double value,d;double delta=pv[i]-pv[j];
        int status=curve(c,length,extent,scale*(pu[i]-pu[j]-delta),&value,&d);
        if(status) return status;s[0]+=value;a0[i]+=d;a0[j]-=d;
        status=curve(c+(size_t)(1+j)*length,length,extent,scale*(pu[i]-delta),&value,&d);
        if(status) return status;s[1]+=value;a1u[i]+=d;a1v[i]-=d;a1v[j]+=d;
        status=curve(c+(size_t)(1+i)*length,length,extent,scale*(pu[j]+delta),&value,&d);
        if(status) return status;s[1]+=value;a1u[j]+=d;a1v[j]-=d;a1v[i]+=d;
        status=curve(c+(size_t)(9+pair)*length,length,extent,-scale*delta,&value,&d);
        if(status) return status;s[2]+=value;a2v[i]-=d;a2v[j]+=d;
    }
    double mean=0.;for(int i=0;i<8;i++) mean+=a1u[i]/8.;
    for(int i=0;i<8;i++) for(int d=0;d<3;d++) {
        jac[3*i+d]=scale/32.*a0[i]*(u[d]-v[d]);
        jac[24+3*i+d]=scale/32.*((a1u[i]-mean)*u[d]+a1v[i]*v[d]);
        jac[48+3*i+d]=scale/32.*a2v[i]*v[d];
    }
    for(int q=0;q<3;q++) s[q]/=32.;return 0;
}

int mass_loss(int n,int k,int ns,int length,int extent,double scale,double temperature,
              double tail_penalty,const double *positions,const double *sources,
              const double *grid,const float *curves,const double *amplitudes,
              const double *snr_factors,double *losses,double *gradients,double *per_case) {
    double *scores=malloc((size_t)ns*k*sizeof(double));
    double *jac=malloc((size_t)k*72*sizeof(double));
    double *cost=malloc((size_t)k*sizeof(double));
    double *pv=malloc((size_t)k*8*sizeof(double));
    if(!scores || !jac || !cost || !pv) {free(scores);free(jac);free(cost);free(pv);return 3;}
    int status=0;double p[24];
    for(int d=0;d<3;d++) {
        double mean=0.;for(int i=0;i<8;i++) mean+=positions[3*i+d]/8.;
        for(int i=0;i<8;i++) p[3*i+d]=positions[3*i+d]-mean;
    }
    for(int j=0;j<k;j++) for(int i=0;i<8;i++) {
        pv[8*j+i]=0.;for(int d=0;d<3;d++) pv[8*j+i]+=p[3*i+d]*grid[3*j+d];
    }
    for(int h=0;h<ns;h++) {losses[h]=0.;for(int d=0;d<24;d++) gradients[24*h+d]=0.;}
    for(int i=0;i<n;i++) {
        const double *u=sources+3*i;const float *c=curves+(size_t)i*37*length;
        double pu[8],top[ns];
        for(int m=0;m<8;m++) {pu[m]=0.;for(int d=0;d<3;d++) pu[m]+=p[3*m+d]*u[d];}
        for(int h=0;h<ns;h++) top[h]=-INFINITY;
        for(int j=0;j<k;j++) {
            const double *v=grid+3*j;double s[3];
            status=response(pu,pv+8*j,u,v,c,length,extent,scale,s,jac+72*j);
            if(status) goto done;
            double dot=u[0]*v[0]+u[1]*v[1]+u[2]*v[2];
            double theta=acos(fmax(-1.,fmin(1.,dot)));
            cost[j]=theta*theta+(theta>=0.3490658503988659?tail_penalty:0.);
            for(int h=0;h<ns;h++) {
                double a=amplitudes[i]*snr_factors[h];double x=s[0]+a*s[1]+a*a*s[2];
                scores[h*k+j]=x;if(x>top[h]) top[h]=x;
            }
        }
        for(int h=0;h<ns;h++) {
            double normalizer=0.,weighted=0.,tail=0.;double a=amplitudes[i]*snr_factors[h];
            for(int j=0;j<k;j++) {
                double w=exp((scores[h*k+j]-top[h])/temperature);scores[h*k+j]=w;
                normalizer+=w;weighted+=w*cost[j];
                const double *v=grid+3*j;
                if(u[0]*v[0]+u[1]*v[1]+u[2]*v[2]<=0.9396926207859084) tail+=w;
            }
            double value=weighted/normalizer;losses[h]+=value/n;
            per_case[(i*ns+h)*2]=value;per_case[(i*ns+h)*2+1]=tail/normalizer;
            for(int j=0;j<k;j++) {
                double w=scores[h*k+j]*(cost[j]-value)/(normalizer*temperature*n);
                const double *g=jac+72*j;
                for(int d=0;d<24;d++) gradients[24*h+d]+=w*(g[d]+a*g[24+d]+a*a*g[48+d]);
            }
        }
    }
done:
    free(scores);free(jac);free(cost);free(pv);return status;
}
