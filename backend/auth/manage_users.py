"""Provision and administer web accounts without exposing passwords in shell history."""

from __future__ import annotations

import argparse
import getpass
import re
import sys

from backend.auth import repository
from backend.auth.security import hash_password
from backend.server.main import PROJECT_ROOT, load_env_file

USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{3,64}$")


def _read_password() -> str:
    password = getpass.getpass("Mật khẩu mới (ít nhất 12 ký tự): ")
    confirmation = getpass.getpass("Nhập lại mật khẩu: ")
    if password != confirmation:
        raise ValueError("Hai lần nhập mật khẩu không khớp")
    return hash_password(password)


def main() -> None:
    load_env_file(PROJECT_ROOT / ".env")
    parser = argparse.ArgumentParser(description="Quản lý tài khoản NetWatch")
    actions = parser.add_subparsers(dest="action", required=True)

    create = actions.add_parser("create", help="Tạo tài khoản")
    create.add_argument("--username", required=True)
    create.add_argument("--role", choices=repository.ROLES, required=True)

    change_role = actions.add_parser("set-role", help="Đổi vai trò tài khoản")
    change_role.add_argument("--username", required=True)
    change_role.add_argument("--role", choices=repository.ROLES, required=True)

    reset_password = actions.add_parser("set-password", help="Đặt lại mật khẩu")
    reset_password.add_argument("--username", required=True)

    actions.add_parser("list", help="Liệt kê tài khoản")
    args = parser.parse_args()

    try:
        if args.action == "create":
            username = args.username.strip().lower()
            if not USERNAME_PATTERN.fullmatch(username):
                raise ValueError("Tên đăng nhập chỉ gồm 3–64 ký tự chữ, số, '.', '_' hoặc '-'")
            user_id = repository.create_user(username, _read_password(), args.role)
            print(f"Đã tạo tài khoản {username} với vai trò {args.role} (ID {user_id}).")
        elif args.action == "set-role":
            changed = repository.set_user_role(args.username.strip().lower(), args.role)
            print("Đã cập nhật vai trò." if changed else "Không tìm thấy tài khoản đang hoạt động.")
        elif args.action == "set-password":
            username = args.username.strip().lower()
            if not repository.set_password(username, _read_password()):
                print("Không tìm thấy tài khoản.")
                return
            user = repository.get_user_by_username(username)
            if user:
                repository.revoke_user_sessions(int(user["user_id"]))
            print("Đã đặt lại mật khẩu và thu hồi các phiên đăng nhập.")
        else:
            for user in repository.list_users():
                state = "active" if user["is_active"] else "disabled"
                print(f"{user['username']}\t{user['role']}\t{state}")
    except ValueError as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
