"""Tính lại các số đo trong báo cáo Đồ án 2 từ dữ liệu gốc. Chỉ đọc, không sửa tệp nào.

Chạy từ thư mục gốc của dự án:  python documents/reports/tinh_so_lieu.py
Cần: mission_reports/run_20261228_*  và  test_data/runs/pose_real_20261228_*.csv
"""
import bisect, csv, glob, json, math, statistics as st

PHASES = [("1. Trước khi có phanh", "0", "183000"), ("2. Chỉnh phanh", "183000", "185348"),
          ("3. Cấu hình cuối, đợt 1", "185348", "194000"), ("4. Sự cố mạch và nguồn", "194000", "213000"),
          ("5. Cấu hình cuối, đợt 2", "213000", "240000")]
OFFSET_MS = 600   # giờ PC đi trước giờ Pi, ms; lấy từ việc so khớp cùng một pose trong hai log


def segment_distance(p, a, b):
    """Khoảng cách từ điểm p tới đoạn ab, công thức (3.1)."""
    length2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
    s = max(0, min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / length2)) if length2 else 0
    return math.hypot(p[0] - a[0] - s * (b[0] - a[0]), p[1] - a[1] - s * (b[1] - a[1]))


def wrap(deg):
    return (deg + 180) % 360 - 180


def load_camera():
    rows = []
    for name in sorted(glob.glob("test_data/runs/pose_real_20261228_*.csv")):
        with open(name) as f:
            for r in csv.DictReader(f):
                if r["has_frame"] == "1":
                    rows.append((int(r["capture_timestamp_ms"]), r["status"], r["x_m"], r["y_m"]))
    rows.sort()
    return rows


def load_runs(camera):
    times, runs = [r[0] for r in camera], []
    for name in sorted(glob.glob("mission_reports/run_20261228_*/*_report.json")):
        name = name.replace("\\", "/")
        folder = name.rsplit("/", 1)[0]
        with open(name, encoding="utf-8") as f:
            j = json.load(f)
        log = [g for g in glob.glob(folder + "/run_*.csv") if "waypoints" not in g][0]
        with open(log, encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["t_s"] and r["t_s"][0] != "#"]
        path = [(w["x_m"], w["y_m"]) for w in j["waypoints"]]
        err = [100 * min(segment_distance((float(r["x_m"]), float(r["y_m"])), path[i], path[i + 1])
                         for i in range(len(path) - 1)) for r in rows]
        start, end = j["started_at_ms"] + OFFSET_MS, j["ended_at_ms"] + OFFSET_MS
        seen = camera[bisect.bisect_left(times, start):bisect.bisect_right(times, end + 1500)]
        during = [r for r in seen if r[0] <= end]
        valid = [(float(x), float(y)) for _, status, x, y in seen if status == "VALID"]
        settled = valid and seen[-1][0] > end + 800
        rid = j["run_id"][13:19]
        runs.append(dict(
            id=rid, gio=f"{rid[:2]}:{rid[2:4]}:{rid[4:]}", folder=folder.split("/")[-1],
            phase=next(n for n, a, b in PHASES if a <= rid < b), state=j["state"], reason=j["reason"],
            points=len(path), length=sum(math.dist(path[i], path[i + 1]) for i in range(len(path) - 1)),
            time=(j.get("metrics") or {}).get("duration_s") or 0,
            mean=st.mean(err) if err else None, rms=math.sqrt(st.mean(e * e for e in err)) if err else None,
            max=max(err) if err else None, rest=100 * math.dist(valid[-1], path[-1]) if settled else None,
            valid=100 * sum(r[1] == "VALID" for r in during) / len(during) if during else None, rows=rows))
    return runs


def load_turns(runs):
    """Mỗi lượt quay = một khối TURN + SETTLE cùng một điểm mốc, sau đó còn chạy tiếp."""
    turns = []
    for run in runs:
        rows, i = run["rows"], 0
        while i < len(rows):
            if rows[i]["mode"] != "TURN" or (i and rows[i - 1]["mode"] == "TURN"):
                i += 1
                continue
            j = i
            while j < len(rows) and rows[j]["mode"] == "TURN":
                j += 1
            k = j
            while k < len(rows) and rows[k]["mode"] == "SETTLE":
                k += 1
            if (k < len(rows) and rows[j]["mode"] == "SETTLE" and rows[k]["mode"] in ("DRIVE", "TURN")
                    and rows[i]["waypoint"] == rows[k]["waypoint"]):
                side = 1 if float(rows[i]["heading_error_deg"]) > 0 else -1
                turns.append(dict(
                    run=run["gio"], folder=run["folder"], t=float(rows[i]["t_s"]), brake=run["id"] >= "183000",
                    start=float(rows[i]["heading_error_deg"]), exit=float(rows[j]["heading_error_deg"]),
                    left=float(rows[k]["heading_error_deg"]),
                    coast=side * wrap(float(rows[k]["heading_deg"]) - float(rows[j]["heading_deg"])),
                    time=float(rows[k]["t_s"]) - float(rows[i]["t_s"]),
                    gyro=all(x["gyro_ok"] == "1" for x in rows[i:k + 1]), next=rows[k]["mode"]))
            i = k
    return turns


def main():
    camera = load_camera()
    runs = load_runs(camera)
    print("== 1. Số lần chạy theo giai đoạn (Bảng 5.1, Hình 5.11)")
    for name, _, _ in PHASES:
        group = [r for r in runs if r["phase"] == name]
        done = sum(r["state"] == "DONE" for r in group)
        reasons = {}
        for r in group:
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
        print(f"{name}: {len(group)} lần, xong {done} ({100 * done / len(group):.0f} %) {reasons}")
    final = [r for r in runs if "Cấu hình cuối" in r["phase"]]
    done = [r for r in final if r["state"] == "DONE"]
    many = [r for r in done if r["points"] >= 3]
    print(f"Tổng {len(runs)} lần; cấu hình cuối {len(final)} lần, xong {len(done)} ({100 * len(done) / len(final):.0f} %)")
    print("== 2. Độ chính xác (Bảng 5.4)")
    for title, group in ((">= 3 điểm mốc", many), ("tất cả lần xong", done)):
        rest = [r["rest"] for r in group if r["rest"] is not None]
        print(f"{title}: n={len(group)} dài {sum(r['length'] for r in group):.1f} m; lệch TB {st.mean(r['mean'] for r in group):.1f}; "
              f"TB lớn nhất {max(r['mean'] for r in group):.1f}; RMS {st.mean(r['rms'] for r in group):.1f}; "
              f"max {max(r['max'] for r in group):.1f}; cuối TB {st.mean(rest):.1f}, max {max(rest):.1f} cm (n={len(rest)}); "
              f"vận tốc TB {sum(r['length'] for r in group) / sum(r['time'] for r in group):.2f} m/s")
    v = [r["valid"] for r in many]
    print(f"Khung hợp lệ (5.2.1): TB {st.mean(v):.1f} %, nhỏ nhất {min(v):.1f} %, số lần >= 95 %: {sum(x >= 95 for x in v)}/{len(v)}")
    print("== 3. Quay tại chỗ (Bảng 5.3)")
    turns = load_turns(runs)
    for title, group in (("không phanh", [t for t in turns if not t["brake"] and t["gyro"]]),
                         ("có phanh", [t for t in turns if t["brake"] and t["gyro"]]),
                         ("có phanh, mất con quay", [t for t in turns if t["brake"] and not t["gyro"]])):
        left, coast = [abs(t["left"]) for t in group], [t["coast"] for t in group]
        print(f"{title}: {len(group)} lượt; trôi {st.mean(coast):.1f} ± {st.pstdev(coast):.1f}; còn lại TB {st.mean(left):.1f}, "
              f"trung vị {st.median(left):.1f}, max {max(left):.1f}; <=10°: {sum(x <= 10 for x in left)}; <=25°: {sum(x <= 25 for x in left)}; "
              f"quay lại {sum(t['next'] == 'TURN' for t in group)}; {st.mean(t['time'] for t in group):.1f} s/lượt; "
              f"góc quay ban đầu TB {st.mean(abs(t['start']) for t in group):.0f}°")
    print("== 4. Tần số pose (5.2.1)")
    gaps = [b[0] - a[0] for a, b in zip(camera, camera[1:]) if 0 < b[0] - a[0] < 1000]
    print(f"khoảng cách giữa hai khung: trung vị {st.median(gaps):.0f} ms; tần số TB {1000 / st.mean(gaps):.1f} Hz (n={len(gaps)})")
    for rid, title in (("164223", "Hình 5.3"), ("215529", "Hình 5.8")):
        run = next(r for r in runs if r["id"] == rid)
        seconds, blocks, prev = {}, {}, None
        for a, b in zip(run["rows"], run["rows"][1:]):
            seconds[a["mode"]] = seconds.get(a["mode"], 0) + float(b["t_s"]) - float(a["t_s"])
        for r in run["rows"]:
            if r["mode"] != prev:
                blocks[r["mode"]] = blocks.get(r["mode"], 0) + 1
            prev = r["mode"]
        mine = [abs(t["left"]) for t in turns if t["run"] == run["gio"]]
        print(f"== 5. {title}, lần {run['gio']}: {run['time']:.1f} s, số khối {blocks}, thời gian "
              f"{ {k: round(x, 1) for k, x in seconds.items()} }, góc còn lại {min(mine):.0f}..{max(mine):.0f}°")


if __name__ == "__main__":
    main()
