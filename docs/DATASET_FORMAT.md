# Dataset Format Documentation

> **Important Notice:** `data/illustrative_dataset.csv` is **ILLUSTRATIVE / SYNTHETIC / DEMONSTRATION DATA** created solely to verify the end-to-end ML training, evaluation, saving, loading, and inference pipeline. When running with this model, the dashboard displays `AI MODEL: DEMONSTRATION MODE`.

---

## 1. CSV Schema

Required header row:
```csv
avg_ear,left_ear,right_ear,mar,blink_rate,eye_closure_duration,perclos,head_pitch,head_yaw,head_roll,yawn_indicator,temporal_variation,label
```

---

## 2. Feature Descriptions

| Column | Type | Description | Typical Range |
|---|---|---|---|
| `avg_ear` | float | Mean of `left_ear` and `right_ear` | `0.08 – 0.38` |
| `left_ear` | float | Left Eye Aspect Ratio (6-point formula) | `0.08 – 0.38` |
| `right_ear` | float | Right Eye Aspect Ratio (6-point formula) | `0.08 – 0.38` |
| `mar` | float | Mouth Aspect Ratio (vertical/horizontal lip ratio) | `0.15 – 0.85` |
| `blink_rate` | float | Blinks counted in rolling window | `0 – 30` |
| `eye_closure_duration` | float | Consecutive frames with eyes closed | `0 – 30+` |
| `perclos` | float | Fraction of frames in window with eyes closed | `0.0 – 1.0` |
| `head_pitch` | float | Head pitch angle (degrees) | `-30.0 – 30.0` |
| `head_yaw` | float | Head yaw angle (degrees) | `-30.0 – 30.0` |
| `head_roll` | float | Head roll angle (degrees) | `-30.0 – 30.0` |
| `yawn_indicator` | float | Binary/float yawn indicator (`1.0` if `mar > threshold`) | `0.0` or `1.0` |
| `temporal_variation` | float | Standard deviation of EAR over rolling window | `0.0 – 0.25` |
| `label` | string | Target class: `SAFE`, `NEEDS_ATTENTION`, or `SEVERE_DROWSINESS` | Enum |

---

## 3. Replacing with a Real Dataset

1. Collect labelled facial feature vectors from real driving/simulator sessions using `FeatureExtractor.extract()`.
2. Save as a CSV file with the exact columns above and valid labels (`SAFE`, `NEEDS_ATTENTION`, `SEVERE_DROWSINESS`).
3. Replace `data/illustrative_dataset.csv` (or update `scripts/train_model.py` path).
4. Re-run `python scripts/train_model.py` or click **Train Model** in the dashboard Settings tab.
