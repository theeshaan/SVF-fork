
int main()
{
    int *p;
    int a,b;

    int **q;
    q = &p;
    p = &a;
    p = &b;
}