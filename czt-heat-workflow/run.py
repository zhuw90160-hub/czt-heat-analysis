"""长株潭热环境全流程入口。原始项目只读，新批次独立输出，按资料可用年份计算并在副本重建知识库。"""
import argparse, bisect, collections, csv, json, math, os, shutil, subprocess, sys, time
from pathlib import Path
from statistics import mean


def read(file):
    with file.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(file, data):
    with file.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def run(file, *args):
    start = time.perf_counter()
    cmd = [sys.executable, "-B", "-X", "utf8", str(file), *map(str, args)]
    print("运行", file.name, *args, flush=True)
    with (out / "日志.txt").open("a", encoding="utf8") as log:
        log.write(json.dumps(cmd, ensure_ascii=False) + "\n")
        log.flush()
        p = subprocess.run(
            cmd,
            cwd=file.parent,
            stdout=log,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        elapsed = time.perf_counter() - start
        log.write(f"\n退出码 {p.returncode} 耗时 {elapsed:.2f} 秒\n")
    check(p.returncode == 0, f"{file.name} 未完成，请查日志.txt")
    return elapsed


def prepare(target_years):
    work = out / "专题副本"
    for prefix in ["2.1", "2.2", "2.3", "2.8"]:
        folder = next(src.glob(prefix + "*"))
        copied = work / folder.name
        shutil.copytree(
            folder,
            copied,
            ignore=shutil.ignore_patterns("03_复现输出", "*.lock", "__pycache__"),
        )
        tools = copied / "02_复现工具与数据说明"
        if opt.mode == "online":
            args = [] if prefix == "2.1" else ["--years", *target_years]
            if prefix == "2.8":
                args += ["--dataset", "pop"]
            if prefix == "2.2" and opt.reselect:
                args += ["--reselect"]
            run(tools / "01_数据下载.py", *args)
        run(tools / "02_数据处理.py")
    return work


def index(data):
    lookup = {r["grid_id"]: (r["row"], r["col"]) for r in data}
    check(
        len(lookup) == len(data) == len(set(lookup.values())) == 36967
        and all(k.strip() for k in lookup),
        "格网编号、行列或总数异常",
    )
    return lookup


def align(rows, coords):
    check(index(rows) == coords, "编号与行列映射不一致")


def merge(work, target_years):
    def rows(pref):
        return read(
            next(work.glob(pref + "*"))
            / "03_复现输出/01_渔网数据库/CZT_Fishnet_1km_attributes.csv"
        )

    data = rows("2.1")
    coords = index(data)
    for pref, cols in [
        ("2.2", ["LST"]),
        ("2.3", ["BU", "CR", "FO", "GR", "WA"]),
        ("2.8", ["POP"]),
    ]:
        block = rows(pref)
        align(block, coords)
        tab = {r["grid_id"]: r for r in block}
        available = set(block[0].keys())
        for yr in target_years:
            for c in cols:
                col_name = c + yr
                check(
                    col_name in available,
                    f"专题 {pref} 输出缺少字段 {col_name}，请确认已下载 {yr} 年原始影像",
                )
                for row in data:
                    row[col_name] = tab[row["grid_id"]][col_name]
    tag = "_".join(target_years)
    file = out / f"合并格网{tag}.csv"
    save(file, data)
    return file


def rebuild(merged_rows=None, target_years=None):
    """在批次副本内重建知识库；若为 local/online 模式，先将本批新算指标回灌副本主表，实现真串联。"""
    k = out / "资料副本"
    shutil.copytree(
        root / "知识库文件夹",
        k,
        ignore=shutil.ignore_patterns("练习成果_*", "*.lock", ".obsidian", "__pycache__"),
    )
    if merged_rows is not None and target_years:
        kb_master = k / "长株潭热环境混合知识库/01_数据资源/研究期全量网格_36967格.csv"
        if kb_master.is_file():
            kb_rows = read(kb_master)
            by_id = {r["grid_id"]: r for r in merged_rows}
            fields = set(kb_rows[0].keys())
            updated_cols = []
            for yr in target_years:
                for p in ("LST", "BU", "CR", "FO", "GR", "WA", "POP"):
                    col_name = p + yr
                    if col_name in fields and col_name in merged_rows[0]:
                        for r in kb_rows:
                            r[col_name] = by_id[r["grid_id"]][col_name]
                        updated_cols.append(col_name)
            if updated_cols:
                save(kb_master, kb_rows)
                print(
                    f"[知识库真串联] 已将本批新算 {len(updated_cols)} 列写入副本主表后再重建练习库",
                    flush=True,
                )
    task = k / "人工复现练习"
    run(task / "重建练习库.py")
    return next(task.glob("练习成果_*"))


def quant(ordered, p):
    pos = (len(ordered) - 1) * p
    a = int(pos)
    return ordered[a] + (ordered[a + 1] - ordered[a]) * (pos - a)


def between(x, y, edges):
    groups = collections.defaultdict(list)
    for v, t in zip(x, y):
        groups[bisect.bisect_left(edges, v) + 1].append(t)
    avg = mean(y)
    ss = sum((v - avg) ** 2 for v in y)
    check(ss > 0 and len(groups) == len(edges) + 1, "空组或温度无变异")
    return (
        sum(len(g) * (mean(g) - avg) ** 2 for g in groups.values()) / ss,
        [len(groups[i]) for i in sorted(groups)],
    )


def main():
    default_years = ["2024"] if opt.mode in ("local", "online") else ["2022", "2023", "2024"]
    years = [str(y) for y in opt.years] if opt.years else default_years

    work = prepare(years) if opt.mode in ("local", "online") else None
    table = merge(work, years) if work else engine / "格网属性.csv"
    data = read(table)
    coords = index(data)

    template = next(src.glob("2.1*")) / "01_渔网数据库/CZT_Fishnet_1km_attributes.csv"
    with template.open(encoding="utf-8-sig", newline="") as fh:
        reference = [{c: r[c] for c in ("grid_id", "row", "col")} for r in csv.DictReader(fh)]
    align(data, index(reference))

    ref = read(engine / "格网属性.csv")
    if work:
        check(coords == index(ref), "与基准行列不符")
        tablemap = {r["grid_id"]: r for r in data}
        data = [tablemap[r["grid_id"]] for r in ref]
        save(table, data)
        diff_rows = []
        ref_cols = set(ref[0].keys())
        for yr in years:
            for f in ["LST", *cuts]:
                cname = f + yr
                if cname in ref_cols:
                    diff_rows.append(
                        dict(
                            field=cname,
                            max_abs=max(
                                abs(float(a[cname]) - float(b[cname]))
                                for a, b in zip(data, ref)
                            ),
                        )
                    )
        if diff_rows:
            save(out / "逐列差值.csv", diff_rows)

    kb = (
        rebuild(data if work else None, years if work else None)
        if opt.kb
        else root / "知识库文件夹/长株潭热环境混合知识库"
    )
    md = next(kb.glob("04_*/06_*.md")).read_text(encoding="utf-8-sig")
    evidence = {}
    for line in md.splitlines():
        if not line.startswith("|"):
            continue
        cells = [v.strip() for v in line.strip("|").split("|")]
        f = cells[0].split()[-1] if cells[0] else ""
        if f in cuts and len(cells) in (4, 7):
            evidence[f, "q" if len(cells) == 7 else "rho"] = (
                cells[2:5] if len(cells) == 7 else cells[1:]
            )

    # 四分位替代分界固定由 2024 基准年构造（即使本次仅复跑非 2024 年份也可稳健运行）
    base_2024_source = data if ("POP2024" in data[0]) else ref
    quartile_cuts = {}
    for f in cuts:
        ordered_24 = sorted(float(r[f + "2024"]) for r in base_2024_source)
        quartile_cuts[f] = sorted(
            set(quant(ordered_24, p) for p in (0.25, 0.5, 0.75)) - {ordered_24[-1]}
        )

    stats = []
    hot = []
    bypop = []
    flags = []
    checks = []
    for year in years:
        col = {f: [float(r[f + year]) for r in data] for f in ["LST", *cuts]}
        for f, x in col.items():
            check(all(map(math.isfinite, x)), f + " 含空值或无穷")
            if f != "LST":
                check(min(x) >= 0 and (f == "POP" or max(x) <= 100), f + " 单位或范围异常")
        y = col["LST"]
        qdir = out / "results" / year
        rho = out / "rho" / (year + ".csv")
        rho.parent.mkdir(exist_ok=True)
        args = ["--year", year, "--input", table]
        run(engine / "scripts/run_analysis.py", *args, "--output", qdir)
        run(engine / "spearman.py", *args, "--results", qdir, "--output", rho)
        run(engine / "scripts/map_year.py", *args, "--results", qdir, "--output", out / "maps" / year)
        log = json.loads((qdir / "run_log.json").read_text(encoding="utf-8-sig"))
        check(log["valid"] == 36967 and log["excluded"] == 0, "共同样本有变化")
        if year == "2024":
            check(log["acceptance"] == "PASS", "2024 基准存在差异")
        q = {r["factor"]: float(r["q"]) for r in read(qdir / "q_results.csv")}
        corr = {r["factor"]: float(r["rho"]) for r in read(rho)}
        check(len(list((out / "maps" / year).rglob("*.png"))) == 4, "请检查地图数量")
        for f, edges in cuts.items():
            v, sizes = between(col[f], y, edges)
            check(abs(v - q[f]) < 1e-10, f + " 两种 q 公式不一致")
            alt = quartile_cuts[f]
            altq, counts = between(col[f], y, alt)
            stats.append(
                dict(
                    year=year,
                    factor=f,
                    n=len(y),
                    q=q[f],
                    rho=corr[f],
                    q_error=abs(v - q[f]),
                    groups=sizes,
                    zero_pct=100 * col[f].count(0) / len(y),
                    quartile_edges=alt,
                    quartile_counts=counts,
                    quartile_q=altq,
                )
            )
            if year in ("2022", "2023", "2024"):
                for metric, val, digits in [("q", q[f], 6), ("rho", corr[f], 4)]:
                    base = float(evidence[f, metric][int(year) - 2022].replace("−", "-"))
                    checks.append(
                        dict(
                            year=year,
                            factor=f,
                            metric=metric,
                            value=val,
                            reference=base,
                            match=round(val, digits) == base,
                        )
                    )
        pg = [bisect.bisect_left(cuts["POP"], v) + 1 for v in col["POP"]]
        fg = [bisect.bisect_left(cuts["FO"], v) + 1 for v in col["FO"]]
        both = {i for i in range(len(y)) if pg[i] == 3 and fg[i] == 1}
        for p in [1, 2, 3]:
            for f in [1, 2, 3]:
                s = [t for i, t in enumerate(y) if pg[i] == p and fg[i] == f]
                bypop.append(dict(year=year, pop=p, forest=f, n=len(s), lst=mean(s) if s else ""))
        for pct in [85, 90, 95]:
            limit = quant(sorted(y), pct / 100)
            ids = {i for i, v in enumerate(y) if v >= limit}
            hot.append(
                dict(
                    year=year,
                    P=pct,
                    threshold=limit,
                    hot=len(ids),
                    both=len(both),
                    overlap=len(ids & both),
                    share=len(ids & both) / len(ids),
                    ratio=len(ids & both) * len(y) / len(ids) / len(both),
                    pop=sum(pg[i] == 3 for i in ids),
                    forest=sum(fg[i] == 1 for i in ids),
                )
            )
            if pct == 90:
                flags.append(ids)

    save(out / "参数复核.csv", stats)
    save(out / "高温叠加.csv", hot)
    save(out / "分层均温.csv", bypop)
    if checks:
        save(out / "知识库核对.csv", checks)
    save(
        out / "高温频次.csv",
        [
            dict(
                grid_id=r["grid_id"],
                **{("hot" + yr): int(i in ids) for yr, ids in zip(years, flags)},
                times=sum(i in ids for ids in flags),
            )
            for i, r in enumerate(data)
        ],
    )
    if checks:
        matched = sum(r["match"] for r in checks)
        status = f"{matched}/{len(checks)} 项与 06 号文档相符。"
    else:
        status = f"已完成 {len(years)} 个新增年份（{','.join(years)}）独立复跑与参数核验。"
    (out / "复核摘要.md").write_text(
        "# 长株潭热环境复核\n\n"
        + status
        + "以下为新批次待审数据。\n\n|年份|因素|q|ρ|\n|---|---|---|---|\n"
        + "".join("|{year}|{factor}|{q:.6f}|{rho:.4f}|\n".format(**r) for r in stats),
        encoding="utf8",
    )
    print(status)
    if checks:
        check(matched == len(checks), "与已发布结果有差异，请复查数据版本、选日与分界。")
    print("完成", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=None, help="项目根目录，默认从脚本所在目录向上查找")
    ap.add_argument("--out", type=Path, required=True, help="新批次目录，须尚未创建")
    ap.add_argument("--mode", choices=["report", "local", "online"], default="report")
    ap.add_argument("--years", type=int, nargs="+", default=None, help="指定复现年份，如 --years 2024 或 --years 2022 2023 2024")
    ap.add_argument("--reselect", action="store_true", help="联网重选典型日（配合 online 使用）")
    ap.add_argument("--test", action="store_true", help="只在模拟表上测试格网检查规则")
    ap.add_argument("--kb", action="store_true", help="在副本中重建练习库（local/online 自动回灌新算字段）")
    opt = ap.parse_args()
    if opt.reselect and opt.mode != "online":
        ap.error("--reselect 配合 online 使用")
    required = ("czt-heat-analysis/references/breaks.json", "长株潭知识库源数据与复现工具", "知识库文件夹")
    candidates = [opt.root.resolve()] if opt.root else list(Path(__file__).resolve().parents[1:3])
    root = next((folder for folder in candidates if all((folder / x).exists() for x in required)), None)
    if root is None:
        ap.error("找不到配套资料。请用 --root 指向同时含 czt-heat-analysis、长株潭知识库源数据与复现工具、知识库文件夹的作业目录。")
    if opt.years and len(set(opt.years)) != len(opt.years):
        ap.error("年份重复，请每年只填写一次。")
    if opt.years and opt.mode == 'report' and not opt.test:
        with (root/"czt-heat-analysis/格网属性.csv").open(encoding="utf-8-sig", newline="") as fh:
            fields=set(next(csv.reader(fh)))
        missing=[str(y) for y in opt.years if any(f+str(y) not in fields for f in ("LST","POP","BU","CR","FO","GR","WA"))]
        if missing:
            ap.error("总表缺少完整字段的年份：" + "、".join(missing))
    print("作业根目录", root, flush=True)
    out = opt.out.resolve()
    src = root / "长株潭知识库源数据与复现工具"
    engine = root / "czt-heat-analysis"
    for protected in [src, engine, root / "知识库文件夹"]:
        check(protected != out and protected not in out.parents, "请将批次保存在数据与工具目录之外")
    cuts = json.loads((engine / "references/breaks.json").read_text(encoding="utf-8-sig"))
    out.mkdir(parents=True, exist_ok=False)
    if opt.test:
        from probes import experiment
        experiment(engine, out, read, save, run, index, align)
    else:
        main()
