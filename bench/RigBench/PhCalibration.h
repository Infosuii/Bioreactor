#pragma once
#include <math.h>

namespace RigPH {
struct Points { float mv4, mv7, mv10; };

struct Fit {
  float slope, offset, low, high;
  bool read(float mv, float &ph) const {
    if (!isfinite(mv) || mv < low || mv > high) return false;
    ph = slope * mv + offset;
    return isfinite(ph);
  }
};

inline bool fit(const Points &p, Fit &out) {
  const float samples[] = {p.mv4, p.mv7, p.mv10};
  for (float mv : samples)
    if (!isfinite(mv) || mv <= 0.0f || mv >= 3300.0f) return false;
  const float a = p.mv7 - p.mv4, b = p.mv10 - p.mv7;
  if (!((a >= 5 && b >= 5) || (a <= -5 && b <= -5))) return false;
  const float mean = (p.mv4 + p.mv7 + p.mv10) / 3.0f;
  float variance = 0;
  for (float mv : samples) variance += (mv - mean) * (mv - mean);
  // Least squares against the reference pH values 4, 7, and 10.
  const float slope = 3.0f * (p.mv10 - p.mv4) / variance;
  out = {slope, 7.0f - slope * mean, fminf(p.mv4, p.mv10), fmaxf(p.mv4, p.mv10)};
  return true;
}
}
