#include "../RigBench/PhCalibration.h"
#include <assert.h>

int main() {
  RigPH::Fit f = {};
  float p = 0;
  assert(RigPH::fit({1000, 1300, 1600}, f));
  assert(f.read(1300, p) && fabsf(p - 7) < 0.001f);
  assert(f.read(1150, p) && fabsf(p - 5.5f) < 0.001f);
  assert(!f.read(999, p) && !f.read(1601, p) && !f.read(NAN, p));
  assert(RigPH::fit({1800, 1500, 1200}, f));
  assert(f.read(1650, p) && fabsf(p - 5.5f) < 0.001f);
  assert(RigPH::fit({1000, 1250, 1600}, f));
  assert(f.read(1250, p) && p > 6.5f && p < 6.8f);
  assert(!RigPH::fit({1000, 1600, 1250}, f));
  assert(!RigPH::fit({1000, 1002, 1500}, f));
  assert(!RigPH::fit({NAN, 1300, 1600}, f));
  assert(!RigPH::fit({1000, 1300, 3300}, f));
}
