#!/usr/bin/env python3
"""Cài Linkly AI (MCP) và bộ skill cho nhiều IDE. Mặc định chỉ xem trước; thêm --apply để ghi."""
import argparse, json, os, shutil, sys, time
from pathlib import Path

SRC = Path(__file__).resolve().parent
IDES = ["vscode", "opencode", "freebuff", "antigravity", "claude-desktop"]
NAME = "linkly-ai"


def app_data(home):
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
    if sys.platform == "darwin":
        return home / "Library/Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")


def config_path(ide, project, home):
    """Trả về None nếu IDE không hỗ trợ cấu hình theo dự án."""
    if ide == "claude-desktop":
        return None if project else app_data(home) / "Claude/claude_desktop_config.json"
    if ide == "vscode":
        return project / ".vscode/mcp.json" if project else app_data(home) / "Code/User/mcp.json"
    if ide == "freebuff":
        return (project or home) / ".agents/mcp.json"
    if ide == "antigravity":
        return project / ".agents/mcp_config.json" if project else home / ".gemini/config/mcp_config.json"
    base = project or home / ".config/opencode"
    jsonc = base / "opencode.jsonc"
    return jsonc if jsonc.exists() else base / "opencode.json"


def entry(ide, command):
    """(khóa gốc, nội dung server) theo định dạng của từng IDE."""
    args = ["mcp", "--client", ide]
    if ide == "opencode":
        return "mcp", {"type": "local", "command": [command, *args], "enabled": True}
    if ide == "vscode":
        return "servers", {"type": "stdio", "command": command, "args": args}
    return "mcpServers", {"command": command, "args": args}


def skills_dir(ide, project, home):
    if ide == "claude-desktop":
        return None
    if ide == "vscode":
        return project / ".github/skills" if project else home / ".copilot/skills"
    if project:
        return project / ".agents/skills"
    return home / (".gemini/config/skills" if ide == "antigravity" else ".agents/skills")


def merge(ide, path, command, apply, force):
    key, server = entry(ide, command)
    data = {}
    if path.exists():
        try:
            text = path.read_text(encoding="utf-8-sig")
            data = json.loads(text) if text.strip() else {}
            if not isinstance(data, dict) or not isinstance(data.get(key, {}), dict):
                raise ValueError("cấu trúc không như mong đợi")
        except (ValueError, UnicodeError) as e:
            print(f"  [CẦN SỬA TAY] {path}: không đọc được ({e}). File giữ nguyên.")
            print(f"  Thêm vào khóa \"{key}\":")
            print(json.dumps({NAME: server}, indent=2))
            return False
    servers = data.setdefault(key, {})
    if ide == "opencode" and isinstance(servers.get("servers"), dict) and "type" not in servers["servers"]:
        servers = servers["servers"]  # cấu hình OpenCode V2
        server = {"type": "local", "command": server["command"], "disabled": False}
    if servers.get(NAME) == server:
        print(f"  [OK] {path}: đã cấu hình đúng")
        return True
    if NAME in servers and not force:
        print(f"  [BỎ QUA] {path}: đã có '{NAME}' với nội dung khác. Dùng --force để thay.")
        return True
    servers[NAME] = server
    if not apply:
        print(f"  [SẼ GHI] {path}")
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_name(f"{path.name}.{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()}.bak")
        shutil.copy2(path, backup)
        print(f"  [SAO LƯU] {backup}")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"  [ĐÃ GHI] {path}")
    return True


def copy_skills(dest, apply):
    source = SRC / "skills"
    if dest.resolve() == source.resolve():
        print(f"  [OK] skill đã nằm đúng chỗ: {dest}")
        return
    new = [d for d in sorted(source.iterdir()) if (d / "SKILL.md").is_file() and not (dest / d.name).exists()]
    if apply:
        for d in new:
            shutil.copytree(d, dest / d.name)
    print(f"  [{'ĐÃ CHÉP' if apply else 'SẼ CHÉP'}] {len(new)} skill -> {dest} (skill trùng tên được giữ nguyên)")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ides", nargs="*", metavar="IDE", help=f"{', '.join(IDES)} (bỏ trống = tất cả)")
    p.add_argument("--project", type=Path, help="cài cho một thư mục dự án thay vì toàn máy")
    p.add_argument("--apply", action="store_true", help="ghi thật (mặc định chỉ xem trước)")
    p.add_argument("--force", action="store_true", help="thay mục linkly-ai đã có")
    p.add_argument("--no-skills", action="store_true", help="không chép skill")
    p.add_argument("--command", help="đường dẫn tới chương trình linkly")
    a = p.parse_args()
    unknown = [i for i in a.ides if i not in IDES]
    if unknown:
        p.error(f"IDE không hợp lệ: {', '.join(unknown)}")
    project = a.project.expanduser().resolve() if a.project else None
    if project and not project.is_dir():
        p.error(f"không có thư mục: {project}")
    home = Path.home()
    found = shutil.which("linkly")
    # Cấu hình theo dự án có thể được chia sẻ nên không ghi đường dẫn riêng của máy.
    command = a.command or ("linkly" if project else found or "linkly")
    if not found and not a.command:
        print("CẢNH BÁO: chưa tìm thấy lệnh 'linkly'. Hãy cài Linkly CLI rồi chạy lại.\n")
    ok = True
    for ide in a.ides or IDES:
        print(ide)
        path = config_path(ide, project, home)
        if path is None:
            print("  [BỎ QUA] chỉ cài toàn máy (chạy không kèm --project)")
            continue
        ok = merge(ide, path, command, a.apply, a.force) and ok
        dest = skills_dir(ide, project, home)
        if dest and not a.no_skills:
            copy_skills(dest, a.apply)
    if not a.apply:
        print("\nĐây là bản xem trước. Thêm --apply để thực hiện.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
