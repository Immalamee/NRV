/* Independent synthetic curves for the browser acceptance test. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(void) {
    double energy, parameter;
    if (scanf("%lf", &energy) != 1) return 2;
#ifdef NAMED
    char variant[40];
    if (scanf("%39s", variant) != 1) return 2;
    if (strcmp(variant, "glass") == 0) parameter = 4.36;
    else if (strcmp(variant, "sand") == 0) parameter = 2.4;
    else return 3;
    FILE *result = fopen("variant-table.txt", "w");
#else
    if (scanf("%lf", &parameter) != 1 || parameter < 1 || parameter > 7) return 2;
    FILE *result = fopen("observations.scv", "w");
#endif
    if (!result) return 4;
#ifdef NAMED
    fprintf(result, "signal,bearing\n");
#else
    fprintf(result, "bearing;intensity\n");
#endif
    for (int angle=10; angle<=170; angle+=5) {
        double t=cos(angle * 0.017453292519943295);
        double value=(energy+1) * (2+parameter*(1+0.55*t)+0.13*parameter*parameter*t*t);
#ifdef NAMED
        fprintf(result, "%.14g,%d\n", value, angle);
#else
        fprintf(result, "%d;%.14g\n", angle, value);
#endif
    }
    fprintf(stderr, "parameter=%.17g energy=%.17g\n", parameter, energy);
    return fclose(result) == 0 ? 0 : 5;
}
