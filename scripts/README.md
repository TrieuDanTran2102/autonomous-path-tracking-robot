# Scripts

- `validate_config.py`: kiểm tra YAML, field bắt buộc và giá trị `null` chưa chốt.
- `analyze_run.py`: tính thời gian, mean/max/RMSE cross-track error và sai số vị trí cuối từ telemetry CSV.

Chạy từ repository root:

```bash
python scripts/validate_config.py config
python scripts/analyze_run.py test_data/fixtures/sample_telemetry.csv
```
