#include <math.h>
#include <stddef.h>
#include <stdlib.h>

/* Finite-waveform energy SRP, including signal-noise and noise-noise terms.
 * Curves: SS, eight S*conj(N_i), 28 N_i*conj(N_j). The positive-lag IFFT
 * convention is the same as the existing CorrelationSearch. No fast-math. */
static int curve(const double *c, int length, int extent, double t,
                 double *value, double *derivative) {
    if (!isfinite(t) || fabs(t)>extent-2) return 1;
    int k=(int)floor(t);
    double f=t-k;
    k+=extent+2;
    if(k<1 || k+2>=length) return 2;
    double p0=c[k-1],p1=c[k],p2=c[k+1],p3=c[k+2];
    double a=p2-p0,b=2*p0-5*p1+4*p2-p3,d=3*(p1-p2)+p3-p0;
    *value=p1+.5*f*(a+f*(b+f*d));
    *derivative=.5*(a+2*f*b+3*f*f*d);
    return 0;
}

static int response(const double *p, const double *u, const double *v,
                    const double *curves, int length, int extent,
                    double scale, double amplitude, double *score, double *jac) {
    for(int d=0;d<24;d++) jac[d]=0.;
    double pu[8],pv[8],sum=0.;
    for(int i=0;i<8;i++) {
        pu[i]=pv[i]=0.;
        for(int d=0;d<3;d++) {pu[i]+=p[3*i+d]*u[d];pv[i]+=p[3*i+d]*v[d];}
    }
    int pair=0;
    for(int i=0;i<8;i++) for(int j=i+1;j<8;j++,pair++) {
        double value,derivative;
        double delta=pv[i]-pv[j];
        int status=curve(curves,length,extent,scale*(pu[i]-pu[j]-delta),&value,&derivative);
        if(status) return status;
        sum+=value;
        for(int d=0;d<3;d++) {
            double g=derivative*scale*(u[d]-v[d]);jac[3*i+d]+=g;jac[3*j+d]-=g;
        }
        status=curve(curves+(size_t)(1+j)*length,length,extent,scale*(pu[i]-delta),&value,&derivative);
        if(status) return status;
        sum+=amplitude*value;
        for(int d=0;d<3;d++) {
            jac[3*i+d]+=amplitude*derivative*scale*(u[d]-v[d]);
            jac[3*j+d]+=amplitude*derivative*scale*v[d];
        }
        status=curve(curves+(size_t)(1+i)*length,length,extent,scale*(pu[j]+delta),&value,&derivative);
        if(status) return status;
        sum+=amplitude*value;
        for(int d=0;d<3;d++) {
            jac[3*i+d]+=amplitude*derivative*scale*v[d];
            jac[3*j+d]+=amplitude*derivative*scale*(u[d]-v[d]);
        }
        status=curve(curves+(size_t)(9+pair)*length,length,extent,-scale*delta,&value,&derivative);
        if(status) return status;
        sum+=amplitude*amplitude*value;
        for(int d=0;d<3;d++) {
            double g=amplitude*amplitude*derivative*scale*v[d];jac[3*i+d]-=g;jac[3*j+d]+=g;
        }
    }
    *score=sum/32.;
    /* All channel signals use centered microphone positions, as in the
     * simulation harness. Chain the centering transform into the gradient. */
    for(int d=0;d<3;d++) {
        double mean=0.;for(int i=0;i<8;i++) mean+=jac[3*i+d]/8.;
        for(int i=0;i<8;i++) jac[3*i+d]=(jac[3*i+d]-mean)/32.;
    }
    return 0;
}

int surface_scores(int k,int length,int extent,double scale,double amplitude,
                   const double *positions,const double *source,const double *grid,
                   const double *curves,double *scores,double *jacobian) {
    double p[24];
    for(int d=0;d<3;d++) {
        double mean=0.;for(int i=0;i<8;i++) mean+=positions[3*i+d]/8.;
        for(int i=0;i<8;i++) p[3*i+d]=positions[3*i+d]-mean;
    }
    for(int j=0;j<k;j++) {
        int status=response(p,source,grid+3*j,curves,length,extent,scale,amplitude,scores+j,jacobian+24*j);
        if(status) return status;
    }
    return 0;
}

int surface_loss(int n,int k,int length,int extent,double scale,double temperature,
                 double tail_penalty,const double *positions,const double *sources,
                 const double *grid,const double *curves,const double *amplitudes,
                 double *loss,double *gradient,double *per_case) {
    double *scores=malloc((size_t)k*sizeof(double));
    double *derivatives=malloc((size_t)k*24*sizeof(double));
    double *costs=malloc((size_t)k*sizeof(double));
    if(!scores || !derivatives || !costs) {free(scores);free(derivatives);free(costs);return 3;}
    double p[24];
    for(int d=0;d<3;d++) {
        double mean=0.;for(int i=0;i<8;i++) mean+=positions[3*i+d]/8.;
        for(int i=0;i<8;i++) p[3*i+d]=positions[3*i+d]-mean;
    }
    *loss=0.;for(int d=0;d<24;d++) gradient[d]=0.;
    for(int i=0;i<n;i++) {
        const double *u=sources+3*i;
        const double *c=curves+(size_t)i*37*length;
        double top=-INFINITY;
        for(int j=0;j<k;j++) {
            const double *v=grid+3*j;
            int status=response(p,u,v,c,length,extent,scale,amplitudes[i],scores+j,derivatives+24*j);
            if(status) {free(scores);free(derivatives);free(costs);return status;}
            double dot=u[0]*v[0]+u[1]*v[1]+u[2]*v[2];
            double theta=acos(fmax(-1.,fmin(1.,dot)));
            costs[j]=theta*theta+(theta>=0.3490658503988659?tail_penalty:0.);
            if(scores[j]>top) top=scores[j];
        }
        double normalizer=0.,weighted=0.,tail=0.;
        for(int j=0;j<k;j++) {
            scores[j]=exp((scores[j]-top)/temperature);
            normalizer+=scores[j];weighted+=scores[j]*costs[j];
            double dot=u[0]*grid[3*j]+u[1]*grid[3*j+1]+u[2]*grid[3*j+2];
            if(dot<=0.9396926207859084) tail+=scores[j];
        }
        double value=weighted/normalizer;
        *loss+=value/n;
        per_case[2*i]=value;per_case[2*i+1]=tail/normalizer;
        for(int j=0;j<k;j++) {
            double weight=scores[j]*(costs[j]-value)/(normalizer*temperature*n);
            for(int d=0;d<24;d++) gradient[d]+=weight*derivatives[24*j+d];
        }
    }
    free(scores);free(derivatives);free(costs);
    return 0;
}
