#!/usr/bin/env python3
import os
import shutil
import subprocess
import sys

HOME = os.path.expanduser("~")
OUT_DIR = os.path.join(HOME, "Workspace", "media_downloads")


def clear():
    os.system("clear")


def ensure_deps():
    os.makedirs(OUT_DIR, exist_ok=True)
    if shutil.which("yt-dlp") is None:
        print("[*] yt-dlp install ho raha hai...")
        subprocess.run(["pkg", "install", "-y", "python-yt-dlp", "ffmpeg"], check=False)


def download_media(source_label, query_or_url, mode):
    query_or_url = query_or_url.strip()
    if not query_or_url:
        print("[!] Link ya search khali hai.")
        return

    is_url = query_or_url.startswith("http://") or query_or_url.startswith("https://")
    target = query_or_url if is_url else f"ytsearch1:{query_or_url}"

    out_tmpl = os.path.join(OUT_DIR, "%(title).80s.%(ext)s")
    cmd = ["yt-dlp", "--no-warnings", "-o", out_tmpl]

    if mode == "mp3":
        cmd += ["-x", "--audio-format", "mp3", "--audio-quality", "0"]
    else:
        cmd += ["-f", "bv*+ba/b", "--merge-output-format", "mp4"]

    cmd.append(target)

    print(f"\n[*] {source_label} -> {mode.upper()} download shuru...")
    res = subprocess.run(cmd)
    if res.returncode == 0:
        print(f"\n[OK] Save ho gaya: {OUT_DIR}")
    else:
        print("\n[!] Download fail hua. Link ya internet check karein.")


def flow(platform):
    while True:
        clear()
        print("=========================================")
        print(f"   REHAN MEDIA STUDIO  //  {platform}")
        print("=========================================")
        if platform == "YOUTUBE":
            print("YouTube Link paste karein YA song ka naam likhein.")
        else:
            print("Instagram Reel / Video / Post ka link paste karein.")
        print("(Wapas jaane ke liye 'b' likhein)\n")

        query = input("Link / Search > ").strip()
        if query.lower() in ("b", "back", "q"):
            return
        if not query:
            continue

        print("\nFormat chunein:")
        print("  1) MP3 (Audio)")
        print("  2) MP4 (Video)")
        fmt = input("Choice (1/2) > ").strip()

        if fmt == "1":
            download_media(platform, query, "mp3")
        elif fmt == "2":
            download_media(platform, query, "mp4")
        else:
            print("[!] Galat option.")

        input("\nEnter dabayein...")


def main():
    ensure_deps()
    while True:
        clear()
        print("=========================================")
        print("      REHAN MEDIA STUDIO (PRO)")
        print("=========================================")
        print("  1) YouTube  (Search / Link -> MP3 & MP4)")
        print("  2) Instagram (Link -> MP3 & MP4)")
        print("  3) Downloads Folder dekhein")
        print("  0) Exit")
        print("=========================================")

        choice = input("Select > ").strip()
        if choice == "1":
            flow("YOUTUBE")
        elif choice == "2":
            flow("INSTAGRAM")
        elif choice == "3":
            print(f"\nFolder: {OUT_DIR}")
            subprocess.run(["ls", "-lh", OUT_DIR], check=False)
            input("\nEnter dabayein...")
        elif choice == "0":
            sys.exit(0)


if __name__ == "__main__":
    main()
