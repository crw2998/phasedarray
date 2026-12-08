#include <math.h>
#include <stddef.h>

/* Same cubic autocorrelation and pair-sum response as FixedLoss._block.
 * Stream each call's small cache directly instead of allocating grid-sized
 * interpolation arrays. No fast-math or approximate trigonometry is used. */
int maximum_responses(int n, int k, int per_call, int curve_length, int extent,
                      double lag_scale, double allowed_dot,
                      const double *positions, const double *sources,
                      const double *directions, const double *kernels,
                      double *maxima) {
    double pairs[28][3];
    int q=0;
    for (int a=0;a<8;a++) for (int b=a+1;b<8;b++,q++)
        for (int d=0;d<3;d++) pairs[q][d]=positions[a*3+d]-positions[b*3+d];
    for (int i=0;i<n;i++) {
        const double *u=sources+i*3;
        const double *curve=kernels+(size_t)i*curve_length;
        const double *grid=directions+(per_call?(size_t)i*k*3:0);
        double best=-1e4;
        for (int j=0;j<k;j++) {
            const double *v=grid+j*3;
            if (u[0]*v[0]+u[1]*v[1]+u[2]*v[2]>allowed_dot) continue;
            double dx=u[0]-v[0],dy=u[1]-v[1],dz=u[2]-v[2],sum=0.;
            for (int p=0;p<28;p++) {
                double lag=(dx*pairs[p][0]+dy*pairs[p][1]+dz*pairs[p][2])*lag_scale;
                if (fabs(lag)>extent-2) return 1;
                int low=(int)lag;
                if (lag<low) low--;
                double fraction=lag-low;
                low+=extent+2;
                if (low<1 || low+2>=curve_length) return 2;
                double p0=curve[low-1],p1=curve[low],p2=curve[low+1],p3=curve[low+2];
                double a=p2-p0,b=2*p0-5*p1+4*p2-p3,c=3*(p1-p2)+p3-p0;
                sum+=p1+.5*fraction*(a+fraction*(b+fraction*c));
            }
            double response=.125+.03125*sum;
            if (response>best) best=response;
        }
        maxima[i]=best;
    }
    return 0;
}
