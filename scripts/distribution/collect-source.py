#!/usr/bin/env python3
"""Collect exact upstream inputs from inventories taken from the final images."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import csv
from email import policy
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import time
import tomllib
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
import zipfile


PYTHON_RECIPE = "3d7e95597e56a415d9e4abc0f15877e005d2cb2e"
NGINX_RECIPE = "d6e8ee84e5fa87b7279a3a25b0b6de7d55c24f3e"
NODE_RECIPE = "1274f3ee37d4d0e59d308ea25b83d9e21e4db862"
PYTHON_SHA256 = "b5796915dc45ff745cfb4e990a7e7c93d6f546328a102ce31448d69ebc37575c"


def request(url, destination=None, check=None):
    if urlsplit(url).scheme != "https":
        raise ValueError(f"Expected HTTPS source URL: {url}")
    for delay in (0, 1, 4, 10):
        time.sleep(delay)
        try:
            with urlopen(Request(url, headers={"User-Agent": "Tusj-source-collector/1"}), timeout=90) as response:
                if destination is None:
                    return response.read()
                if urlsplit(response.url).scheme != "https":
                    raise ValueError(f"Source download redirected away from HTTPS: {url}")
                digest = hashlib.new(check[0]) if check else None
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("wb") as output:
                    for chunk in iter(lambda: response.read(1024 * 1024), b""):
                        output.write(chunk)
                        if digest:
                            digest.update(chunk)
                if destination.stat().st_size == 0 or digest and digest.hexdigest() != check[1]:
                    raise ValueError(f"Empty or corrupt source archive: {url}")
                return
        except (URLError, TimeoutError, OSError) as error:
            if delay == 10 or isinstance(error, HTTPError) and error.code in (403, 404, 410):
                raise


def safe_name(filename):
    if not filename or filename in (".", "..") or "/" in filename or "\\" in filename:
        raise ValueError(f"Unsafe archive filename: {filename}")
    return filename


def parallel(action, work):
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(action, sorted(work)))


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def control_sections(text):
    for section in text.strip().split("\n\n"):
        yield BytesParser(policy=policy.compat32).parsebytes(section.encode())


def debian_sources(status_files, output):
    packages = {}
    for status in status_files:
        for package in control_sections(status.read_text(encoding="utf-8")):
            if package.get("Status") != "install ok installed":
                continue
            name, version = package["Package"], package["Version"]
            source = (package.get("Source") or name).split(maxsplit=1)
            source_version = source[1].strip("()") if len(source) == 2 else version
            packages[name, version, package["Architecture"]] = (source[0], source_version)
    if not packages:
        raise ValueError("Debian runtime inventory is empty")
    write_json(output / "debian-packages.json", [
        dict(name=name, version=version, arch=arch, source=source, source_version=source_version)
        for (name, version, arch), (source, source_version) in sorted(packages.items())
    ])

    def collect(item):
        package, version = item
        api = f"https://snapshot.debian.org/mr/package/{quote(package, safe='')}/{quote(version, safe='')}/srcfiles?fileinfo=1"
        reply = json.loads(request(api))
        folder = output / "debian" / safe_name(f"{package}_{version}")
        for candidates in reply["result"]:
            digest = candidates["hash"]
            filename = safe_name(reply["fileinfo"][digest][0]["name"])
            request(f"https://snapshot.debian.org/file/{digest}", folder / filename, ("sha1", digest))
        descriptors = list(folder.glob("*.dsc"))
        if len(descriptors) != 1:
            raise ValueError(f"Expected one Debian source descriptor for {package} {version}")
        descriptor = descriptors[0].read_text(encoding="utf-8")
        checksums = descriptor.split("\nChecksums-Sha256:\n", 1)[1]
        names = set()
        for line in checksums.splitlines():
            if not line.startswith(" "):
                break
            digest, size, filename = line.split()
            archive = folder / safe_name(filename)
            with archive.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != digest or archive.stat().st_size != int(size):
                raise ValueError(f"Debian .dsc checksum mismatch: {archive}")
            names.add(filename)
        if not names:
            raise ValueError(f"No source parts in {descriptors[0]}")

    parallel(collect, set(packages.values()))


def pypi_sources(metadata_files, output):
    packages = {}
    records = {}
    for filename in metadata_files:
        package = BytesParser(policy=policy.compat32).parsebytes(filename.read_bytes())
        packages[package["Name"], package["Version"]] = (
            package.get("License-Expression") or package.get("License") or
            [item for item in package.get_all("Classifier", []) if item.startswith("License ::")]
        )
        records.setdefault((package["Name"], package["Version"]), []).append(filename.with_name("RECORD"))
    if not packages or ("brother_ql_next", "0.12.0") not in packages:
        raise ValueError("Expected installed brother_ql_next 0.12.0 in Python inventory")
    write_json(output / "python-packages.json", [
        dict(name=name, version=version, license=license_text)
        for (name, version), license_text in sorted(packages.items())
    ])

    def collect(item):
        name, version = item
        release = json.loads(request(f"https://pypi.org/pypi/{quote(name)}/{quote(version)}/json"))
        source = next((file for file in release["urls"] if file["packagetype"] == "sdist"), None)
        if source is None:
            if (name, version) != ("typish", "1.9.3"):
                raise ValueError(f"No verified source archive for wheel-only package {name} {version}")
            typish_source(output / "pypi", release["urls"], records[item])
            return
        archive = output / "pypi" / safe_name(source["filename"])
        request(source["url"], archive, ("sha256", source["digests"]["sha256"]))
        if name.replace("_", "-").lower() == "pydantic-core":
            collect_cargo(archive, output / "cargo" / safe_name(version))

    build_tools = {tuple(line.split("==", 1)) for line in Path("backend/build-requirements.txt").read_text().splitlines()
                   if line and not line.startswith("#")}
    parallel(collect, set(packages) | build_tools)


def typish_source(output, files, records):
    # The published wheel is pure Python and its source differs from the tag.
    # Retain its exact modifiable files, plus the upstream setup recipe and license.
    release = next(file for file in files if file["filename"] == "typish-1.9.3-py3-none-any.whl")
    wheel = output / release["filename"]
    request(release["url"], wheel, ("sha256", release["digests"]["sha256"]))
    request("https://codeload.github.com/ramonhagenaars/typish/tar.gz/refs/tags/v1.9.3",
            output / "typish-1.9.3-upstream.tar.gz")
    with zipfile.ZipFile(wheel) as source:
        for record in records:
            with record.open(newline="") as stream:
                installed = {path: digest for path, digest, _ in csv.reader(stream) if path.endswith(".py")}
            if not any(path.startswith("typish/") for path in installed):
                raise ValueError(f"No source hashes in {record}")
            for path, digest in installed.items():
                raw = source.read(path)
                expected = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
                if f"sha256={expected}" != digest:
                    raise ValueError(f"Installed typish source does not match the release wheel: {path}")
    (output / "typish-1.9.3-source.txt").write_text(
        "The PyPI wheel is pure Python and contains the exact distributed .py source files. "
        "The upstream tag archive contains the packaging recipe and MIT notice. "
        "Its code differs from the published wheel; use the wheel's source for the distributed files.\n",
        encoding="utf-8",
    )


def collect_cargo(archive, output):
    with tarfile.open(archive) as source:
        lock = next(member for member in source if member.name.count("/") == 1 and member.name.endswith("/Cargo.lock"))
        manifest = source.extractfile(lock).read()
    output.mkdir(parents=True, exist_ok=True)
    (output / "Cargo.lock").write_bytes(manifest)
    crates = {(crate["name"], crate["version"]): crate
               for crate in tomllib.loads(manifest.decode())["package"] if crate.get("source") }

    def collect(item):
        crate = crates[item]
        if crate["source"] != "registry+https://github.com/rust-lang/crates.io-index":
            raise ValueError(f"Unmapped Cargo registry or git source: {crate['source']}")
        name, version = safe_name(crate["name"]), safe_name(crate["version"])
        filename = f"{name}-{version}.crate"
        request(f"https://static.crates.io/crates/{name}/{filename}", output / filename,
                ("sha256", crate["checksum"]))

    parallel(collect, crates)


def npm_download(url, integrity, output):
    algorithm, encoded = integrity.split("-", 1)
    digest = base64.b64decode(encoded).hex()
    filename = safe_name(Path(urlsplit(url).path).name)
    archive = output / digest[:16] / filename
    request(url, archive, (algorithm, digest))
    return archive


def npm_sources(lockfile, output):
    lock = json.loads(lockfile.read_text(encoding="utf-8"))
    inventory = {path: package for path, package in lock["packages"].items() if path}
    write_json(output / "npm-packages.json", inventory)

    def collect(item):
        npm_download(*item, output / "npm")

    # Platform-specific native npm binaries are tools from the Node build stage.
    # Keep their lock records, without re-distributing their object code as source.
    parallel(collect, {(entry["resolved"], entry["integrity"]) for entry in inventory.values()
                       if not entry.get("cpu") and not entry.get("os")})


def mdi_sources(output):
    version = "7.4.47"
    for package in ("font", "svg"):
        metadata = json.loads(request(f"https://registry.npmjs.org/@mdi%2F{package}/{version}"))
        dist = metadata["dist"]
        archive = npm_download(dist["tarball"], dist["integrity"], output / "pictogrammers")
        if package == "font":
            with tarfile.open(archive) as contents:
                for path in ("fonts/materialdesignicons-webfont.ttf", "LICENSE"):
                    upstream = contents.extractfile(f"package/{path}").read()
                    local = (Path("backend/assets/mdi") / Path(path).name).read_bytes()
                    if path == "LICENSE":
                        upstream, local = (text.replace(b"\r\n", b"\n") for text in (upstream, local))
                    if upstream != local:
                        raise ValueError(f"Bundled Pictogrammers file differs from @mdi/font {version}: {path}")


def alpine_sources(databases, output):
    packages = {}
    architectures = set()
    for database in databases:
        architectures.add(database.parent.name)
        for section in database.read_text(encoding="utf-8").strip().split("\n\n"):
            package = dict(line.split(":", 1) for line in section.splitlines() if ":" in line)
            if package.get("P"):
                packages[package["P"], package["V"], package["A"]] = package
    if not packages or not any(name == "nginx" for name, _, _ in packages):
        raise ValueError("Alpine runtime inventory is incomplete")
    write_json(output / "alpine-packages.json", list(packages.values()))
    recipes = {(pkg["o"], pkg["c"], pkg["V"]) for pkg in packages.values() if pkg["o"] != "nginx"}

    # The Alpine Linux GitHub mirror carries the same Git objects as GitLab.
    # Fetch the installed commits, not the moving stable branch or the current recipes.
    with tempfile.TemporaryDirectory(prefix="tusj-aports-") as repository:
        def git(*args, **kwargs):
            return subprocess.run(["git", "-C", repository, *args], check=True, **kwargs)

        git("init", "--quiet", "--bare")
        git("remote", "add", "origin", "https://github.com/alpinelinux/aports.git")
        git("fetch", "--quiet", "--filter=blob:none", "--depth=1", "origin",
            *sorted({revision for _, revision, _ in recipes}))
        (output / "alpine").mkdir(exist_ok=True)
        for name, revision, version in sorted(recipes):
            filename = safe_name(f"{name}-{revision}-{version}")
            target = output / "alpine" / filename
            archive = output / "alpine" / f"{filename}.tar.gz"
            directories = git("ls-tree", "--name-only", revision, "--", f"main/{name}", f"community/{name}",
                              capture_output=True, text=True).stdout.splitlines()
            if len(directories) != 1:
                raise ValueError(f"No unique Alpine build recipe for {name} {revision}: {directories}")
            git("archive", "--format=tar.gz", f"--prefix=aports-{revision}/", f"--output={archive}",
                revision, directories[0])
            with tarfile.open(archive) as source:
                if not any(member.name.endswith(f"/{name}/APKBUILD") for member in source):
                    raise ValueError(f"Missing APKBUILD for {name} {revision}")
                source.extractall(target, filter="data")
    for arch in sorted(architectures):
        if arch not in ("amd64", "arm64"):
            raise ValueError(f"Unexpected Alpine inventory platform: {arch}")
        subprocess.run([
            "docker", "run", "--rm", "--platform", f"linux/{arch}", "-v", f"{output / 'alpine'}:/work",
            "-v", f"{Path(__file__).with_name('fetch-aports.sh').resolve()}:/fetch-aports.sh:ro",
            "docker.io/library/alpine:3.24", "sh", "/fetch-aports.sh", str(os.getuid()), str(os.getgid()),
        ], check=True)
    for name, version, _ in packages:
        if name == "nginx":
            upstream, revision = version.split("-r")
            request(f"https://nginx.org/download/nginx-{upstream}.tar.gz", output / "nginx" / f"nginx-{upstream}.tar.gz")
            request(f"https://codeload.github.com/nginx/pkg-oss/tar.gz/refs/tags/{upstream}-{revision}",
                    output / "nginx" / f"pkg-oss-{upstream}-{revision}.tar.gz")
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=("backend", "frontend"))
    parser.add_argument("inventory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    inventory, output = args.inventory.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if args.service == "backend":
        pypi_sources(inventory.glob("*/python/*/METADATA"), output)
        mdi_sources(output)
        debian_sources(inventory.glob("*/dpkg-status"), output)
        request("https://www.python.org/ftp/python/3.12.16/Python-3.12.16.tar.xz",
                output / "base" / "Python-3.12.16.tar.xz", ("sha256", PYTHON_SHA256))
        request(f"https://codeload.github.com/docker-library/python/tar.gz/{PYTHON_RECIPE}",
                output / "base" / f"docker-library-python-{PYTHON_RECIPE}.tar.gz")
    else:
        npm_sources(Path("frontend/package-lock.json"), output)
        alpine_sources(inventory.glob("*/apk-installed"), output)
        for repo, revision in (("nginx/docker-nginx", NGINX_RECIPE), ("nodejs/docker-node", NODE_RECIPE)):
            request(f"https://codeload.github.com/{repo}/tar.gz/{revision}",
                    output / "base" / f"{repo.split('/')[1]}-{revision}.tar.gz")
    shutil.copytree(inventory, output / "inventory", symlinks=True)


if __name__ == "__main__":
    main()
