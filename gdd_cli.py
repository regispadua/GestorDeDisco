# -*- coding: utf-8 -*-
"""CLI do Gestor de Disco (gdd): automacao, scripts e integração.

Exemplos:
  gdd scan C:\\ --json
  gdd health
  gdd search C: "videos acima de 1 GB" --build
  gdd report passport.pdf
  gdd backup D:\\Fotos E:\\Backup --verify
  gdd media --json
  gdd monitor --seconds 5
  gdd update --check
"""
import argparse
import json
import os
import sys
import threading
import time

from disk_core import APP_NAME, VERSION, fmt_size, scan_tree_parallel, smartctl_info_json, smartctl_list_drives
from disk_media import list_removable_media
from disk_backup import backup as do_backup, verify as do_verify, last_backup_info
from disk_mft import build_index, index_status, parse_query, search_index
from disk_monitor import Monitor, diagnose
from disk_photos import scan_photos
from disk_report import gather_passport, write_html, write_pdf
from disk_updater import check_latest, download_asset, expected_sha256, find_asset, sha256_file


def _json(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def cmd_scan(args):
    root = os.path.abspath(args.path)
    if not os.path.isdir(root):
        print(f"Pasta inválida: {root}", file=sys.stderr)
        return 2
    total, files, latest, children = scan_tree_parallel(root, threading.Event())
    top = sorted(children.values(), key=lambda c: -c["size"])[:args.top]
    data = {
        "root": root, "total_bytes": total, "total": fmt_size(total), "files": files,
        "top": [{"path": c["path"], "bytes": c["size"], "size": fmt_size(c["size"])} for c in top],
    }
    if args.json:
        _json(data)
    else:
        print(f"{root}: {fmt_size(total)} em {files:,} arquivos")
        for c in data["top"]:
            print(f"  {c['size']:>10}  {c['path']}")
    return 0


def cmd_health(args):
    drives = smartctl_list_drives()
    out = []
    for dev in drives:
        info = smartctl_info_json(dev)
        out.append({k: info.get(k) for k in ("device", "model", "serial", "capacity", "health",
                                             "temp", "hours", "type", "score")})
    if args.json:
        _json(out)
    else:
        if not out:
            print("Nenhum disco acessível via smartctl.")
        for d in out:
            print(f"{d['device']}: {d['model']} | {d['capacity']} | SMART {d['health']} | "
                  f"{d['temp']} C | score {d['score']} | {d['hours']} h")
    return 0


def cmd_search(args):
    volume = args.volume.strip().rstrip(":").upper()
    status = index_status(volume)
    if args.build or not status:
        print(f"Indexando {volume}: ...", file=sys.stderr)

        def prog(pct, msg):
            print(f"[{pct:3d}%] {msg}", file=sys.stderr)

        r = build_index(volume, progress_cb=prog)
        if not r.get("ok"):
            print(f"Falha: {r.get('error')}", file=sys.stderr)
            return 1
        status = index_status(volume)
    parsed = parse_query(args.query)
    results = search_index(
        volume, parsed["query"], category=args.category or parsed["category"],
        min_size=args.min_size * 1024 * 1024 if args.min_size else parsed["min_size"],
        max_size=args.max_size * 1024 * 1024 if args.max_size else parsed["max_size"],
        older_days=args.older_days if args.older_days is not None else parsed["older_days"],
        limit=args.limit,
    )
    data = {"volume": volume, "index": status, "parsed": parsed, "results": results}
    if args.json:
        _json(data)
    else:
        print(f"{len(results)} resultado(s) em {volume}: (índice: {status.get('method')}, {status.get('count')} itens)")
        for r in results:
            kind = "DIR " if r["is_dir"] else "FILE"
            print(f"  {kind} {fmt_size(r['size']):>10}  {r['modified']}  {r['path']}")
    return 0


def cmd_report(args):
    data = gather_passport()
    out = os.path.abspath(args.out)
    if out.lower().endswith(".html"):
        write_html(out, data)
    else:
        write_pdf(out, data)
    print(f"Relatório gerado: {out} ({os.path.getsize(out):,} bytes)")
    return 0


def cmd_backup(args):
    r = do_backup(args.source, args.dest, incremental=not args.full, password=args.password or "")
    if not r.get("ok"):
        print(f"Falha: {r.get('error')}", file=sys.stderr)
        return 1
    print(f"Backup: {r.get('added')} novo(s), {r.get('skipped')} inalterado(s), "
          f"{fmt_size(r.get('bytes_added'))} adicionados.")
    if args.verify:
        v = do_verify(args.dest, password=args.password or "")
        print(f"Verificação: {'OK' if v.get('ok') else 'FALHOU'} ({v.get('checked')} arquivos)")
        if not v.get("ok"):
            for f in v.get("failed") or []:
                print("  ", f)
            return 1
    return 0


def cmd_media(args):
    media = list_removable_media()
    if args.json:
        _json(media)
    else:
        if not media:
            print("Nenhuma mídia removível conectada.")
        for m in media:
            print(f"Disco {m.get('Number')}: {m.get('Model')} | {fmt_size(m.get('Size'))} | "
                  f"{m.get('BusType')} | {m.get('PartitionStyle')} | {m.get('Health')}")
            for p in m.get("Partitions") or []:
                print(f"   {p.get('DriveLetter') or '-'}: {p.get('FileSystem')} "
                      f"{fmt_size(p.get('Size'))} livre {fmt_size(p.get('Free'))}")
    return 0


def cmd_monitor(args):
    m = Monitor()
    m.sample()
    time.sleep(max(0.5, args.seconds))
    s = m.sample()
    findings = [{"level": lvl, "text": txt} for lvl, txt in diagnose(s)]
    data = {
        "total": {k: round(v, 2) for k, v in (s.get("total") or {}).items()},
        "disks": {k: {kk: round(vv, 2) for kk, vv in v.items() if isinstance(vv, (int, float))}
                  for k, v in (s.get("disks") or {}).items()},
        "top": s.get("top"), "cpu": s.get("cpu"), "mem": s.get("mem"),
        "diagnosis": findings,
    }
    if args.json:
        _json(data)
    else:
        t = s.get("total") or {}
        print(f"Leitura {t.get('read_bps', 0) / 1048576:.2f} MB/s | "
              f"Escrita {t.get('write_bps', 0) / 1048576:.2f} MB/s | "
              f"IOPS {t.get('iops', 0):.0f} | Latência {t.get('latency_ms', 0):.1f} ms")
        for f in findings:
            print(f"[{f['level']}] {f['text']}")
    return 0


def cmd_update(args):
    r = check_latest()
    if not r.get("ok"):
        print(f"Falha: {r.get('error')}", file=sys.stderr)
        return 1
    print(f"Última release: {r.get('tag')} ({r.get('published')})")
    if args.download:
        asset = find_asset(r, ".exe")
        if not asset:
            print("Nenhum .exe na release.", file=sys.stderr)
            return 1
        out = args.out or os.path.join(os.path.expanduser("~"), "Downloads", asset["name"])
        ok, msg = download_asset(asset["url"], out, progress_cb=lambda p, m: print(f"[{p:3d}%] {m}", file=sys.stderr))
        if not ok:
            print(f"Falha no download: {msg}", file=sys.stderr)
            return 1
        sha = sha256_file(out)
        expected = expected_sha256(r.get("notes"), asset["name"])
        print(f"Baixado: {out}\nSHA256: {sha}")
        if expected:
            print(f"Hash da release: {'CONFERE' if expected == sha else 'NAO CONFERE'}")
    return 0


def cmd_diagnose(args):
    from disk_monitor import quick_diagnosis
    s, findings = quick_diagnosis()
    data = {"total": s.get("total"), "top": s.get("top"), "cpu": s.get("cpu"), "mem": s.get("mem"),
            "diagnosis": [{"level": l, "text": t} for l, t in findings]}
    if args.json:
        _json(data)
    else:
        for l, t in findings:
            print(f"[{l}] {t}")
    return 0


def cmd_photos(args):
    groups = scan_photos(args.path, threshold=args.threshold,
                         progress_cb=lambda n, m: print(m, file=sys.stderr) if args.verbose else None)
    data = [{"count": g["count"], "total_size": g["total_size"], "wasted": g["wasted"],
             "keeper": g["keeper"], "files": [f["path"] for f in g["files"]]} for g in groups]
    if args.json:
        _json(data)
    else:
        print(f"{len(groups)} grupo(s) de fotos semelhantes.")
        for g in groups:
            print(f"  {g['count']} arquivos | desperdício potencial {fmt_size(g['wasted'])} | {g['keeper']}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="gdd", description=f"{APP_NAME} v{VERSION} - CLI")
    p.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("scan", help="Analisa espaço de uma pasta")
    s.add_argument("path")
    s.add_argument("--json", action="store_true")
    s.add_argument("--top", type=int, default=15)
    s.set_defaults(func=cmd_scan)

    s = sub.add_parser("health", help="Saúde SMART dos discos")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_health)

    s = sub.add_parser("search", help="Busca instantânea no índice MFT")
    s.add_argument("volume")
    s.add_argument("query")
    s.add_argument("--category", choices=["videos", "fotos", "imagens", "documentos", "musicas",
                                          "compactados", "instaladores", "codigo"])
    s.add_argument("--min-size", type=float, help="Tamanho mínimo em MB")
    s.add_argument("--max-size", type=float, help="Tamanho máximo em MB")
    s.add_argument("--older-days", type=int)
    s.add_argument("--limit", type=int, default=200)
    s.add_argument("--build", action="store_true", help="Reconstrói o índice antes de buscar")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("report", help="Gera Disk Passport PDF/HTML")
    s.add_argument("out")
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("backup", help="Backup incremental verificado")
    s.add_argument("source")
    s.add_argument("dest")
    s.add_argument("--full", action="store_true")
    s.add_argument("--password")
    s.add_argument("--verify", action="store_true")
    s.set_defaults(func=cmd_backup)

    s = sub.add_parser("media", help="Lista mídias removíveis")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_media)

    s = sub.add_parser("monitor", help="Monitor de I/O e diagnóstico")
    s.add_argument("--seconds", type=float, default=3)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_monitor)

    s = sub.add_parser("diagnose", help="Por que o PC está lento?")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_diagnose)

    s = sub.add_parser("photos", help="Fotos semelhantes")
    s.add_argument("path")
    s.add_argument("--threshold", type=int, default=6)
    s.add_argument("--json", action="store_true")
    s.add_argument("--verbose", action="store_true")
    s.set_defaults(func=cmd_photos)

    s = sub.add_parser("update", help="Verifica atualizações no GitHub")
    s.add_argument("--download", action="store_true")
    s.add_argument("--out")
    s.set_defaults(func=cmd_update)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
