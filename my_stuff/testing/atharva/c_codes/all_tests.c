#include <stdlib.h>

int func() { 
    int num;

    // internal static test
    static int *si;
    si = &num;

    // use of static variables
    int *p = si;
    
    // function mapping test
    int *q = &num; 

    // definition post declaration test
    int *post_decl;
    post_decl = &num;

    return 0;
}

int num;
int *y = &num; // global variable mapping test
int *q = &num; // disambiguation test
static int *se = NULL; // external static test

static int *se_unused = NULL; // unused external static test

int main()
{
    int num;
    int *arr = (int*)malloc(sizeof(int)*5); // dynamic allocation test
    int *p = &num;

    // set of pointee test
    int num2;
    int *q = &num2;
    q = se; // external static use test
    q = &num; // reassignment test
}

