# pH buffer readings, 2 December 2026

The Arduino Uno samples its A0 input 20 times per second and reports a rolling average over 20 output readings. The buffer labels in the CSVs are the reference values supplied at the bench. The first 20 readings of each capture are marked `warmup`. The following 60 are marked `measurement`.

Use `adc_counts_rolling` to compare the buffer signals. In the reference captures, `displayed_ph` was produced by the previous firmware using the manufacturer's example slope and `PH_OFFSET = -1.881062`. The CSVs also retain the serial lines and host capture times in UTC. Buffer temperature was not recorded.

| Buffer label | Capture | Measurements | Mean ADC | ADC range | Mean displayed pH |
| --- | --- | ---: | ---: | --- | ---: |
| pH 7 | [ph-7.csv](ph-7.csv) | 60 | 393.1995 | 393.17–393.24 | 4.8387 |
| pH 4 | [ph-4.csv](ph-4.csv) | 60 | 347.4193 | 346.08–348.63 | 4.0563 |
| pH 10 | [ph-10.csv](ph-10.csv) | 60 | 436.2740 | 429.86–439.00 | 5.5748 |
| pH 10 repeat | [ph-10-repeat.csv](ph-10-repeat.csv) | 60 | 439.9192 | 439.64–440.05 | 5.6371 |

The first pH 10 ADC average rose from 434.3233 in the first 30 measurements to 438.2247 in the last 30. In the repeat capture, the two halves averaged 440.0160 and 439.8223 ADC counts. The fit uses the steadier repeat as the pH 10 reference.

## Calibration fit

The [calibration plot](calibration.png) shows one point per buffer. Each point uses the mean ADC count from 60 measurement rows, with the 20 warm-up readings excluded. An equally weighted least-squares line gives `pH = 0.0648627513 × ADC counts − 18.52431424`.

| Reference pH | Mean ADC counts | Fitted pH | Fitted minus reference |
| ---: | ---: | ---: | ---: |
| 4.00 | 347.4193 | 4.0103 | +0.0103 |
| 7.00 | 393.1995 | 6.9797 | −0.0203 |
| 10.00 | 439.9192 | 10.0101 | +0.0101 |

These residuals describe the fit to the three buffers used to set the coefficients. Independent accuracy remains to be measured.

## Post-upload water sample

The [post-upload capture](post-upload.csv) contains 60 measurements in water of unknown reference pH. The readings matched the new conversion and averaged pH 9.1426, with a range of 8.9022–9.3785. The `buffer_ph` column is blank for this capture. The three calibration references are the buffer captures above.

## Check in the pH 10 buffer

After moving the probe from water into the pH 10 buffer, the [first check](ph-10-check.csv) averaged pH 9.6912 over 60 measurements as the probe was still settling. The firmware used the three-buffer calibration above.

The [repeat check](ph-10-check-repeat.csv) averaged pH 10.0078 over 60 measurements, with readings from 9.9821 to 10.0215. This checks repeatability in a buffer used for calibration.
