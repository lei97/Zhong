import argparse
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from build_summary import PORTABLE_RULES, REFERENCES, SKILL


ROOT = Path(__file__).resolve().parents[1]

# A checkout may contain draft specifications or references from an older Skill.
LIGHT_FILES = {
    Path("LICENSE"),
    Path("docs/install.md"),
    SKILL / "SKILL.md",
    REFERENCES / "records.md",
    *PORTABLE_RULES,
}
FULL_FILES = LIGHT_FILES | {
    *PORTABLE_RULES.values(),
    Path("specifications/modes.md"),
    Path("specifications/source-of-truth.md"),
    Path("specifications/terminology.md"),
    Path("specifications/yaml-profile.md"),
    Path("requirements.txt"),
    Path("schemas/knowledge.schema.json"),
    Path("scripts/validate_truth.py"),
}


def required_file(source):
    path = ROOT / source
    if not path.is_file():
        raise OSError(f"Expected a file at {path}")
    return path


def main():
    parser = argparse.ArgumentParser(description="Build a portable Zhong ZIP.")
    parser.add_argument("variant", choices=("light", "full"))
    parser.add_argument("output", type=Path, help="path to a new ZIP file")
    args = parser.parse_args()

    files = FULL_FILES if args.variant == "full" else LIGHT_FILES
    archive = BytesIO()
    try:
        rule_bytes = {source: required_file(source).read_bytes() for source in PORTABLE_RULES.values()}
        with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
            for path in sorted(files):
                source = PORTABLE_RULES.get(path, path)
                if source in rule_bytes:
                    bundle.writestr(path.as_posix(), rule_bytes[source])
                else:
                    bundle.write(required_file(source), arcname=path.as_posix())

        output = args.output.open("xb")
        try:
            with output:
                output.write(archive.getbuffer())
        except OSError:
            args.output.unlink(missing_ok=True)
            raise
    except FileExistsError:
        parser.exit(1, f"Output already exists: {args.output}\n")
    except OSError as exc:
        parser.exit(1, f"Could not build distribution: {exc}\n")

    print(f"Built {args.variant} distribution at {args.output}")


if __name__ == "__main__":
    main()
