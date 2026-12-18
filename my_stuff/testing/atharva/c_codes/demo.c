void f() {
    int a;
    int *p = &a;
}

int x;
int *q = &x;
int *y = &x;

int main() {
    int a;
    int *p = &a;
    return 0;
}