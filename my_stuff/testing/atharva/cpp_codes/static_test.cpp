#include <iostream>
using namespace std;

class Base {
public:
    static int *ctr_ptr;
    static void set_ctr_ptr(int *ctr) { 
        ctr_ptr = ctr;
    }
    
    static int get_ctr() { 
        return *ctr_ptr;
    }

    static void increment() { 
        *ctr_ptr += 1;
    }


    Base() { 
        increment();
    }
};
int *Base::ctr_ptr = nullptr;

int main() { 
    int ctr = 0;
    Base::set_ctr_ptr(&ctr);

    Base obj1;
    Base obj2;
    Base obj3;

    cout << Base::get_ctr() << endl;

    return 0;
}


