from pathlib import Path

from tools.checks import links


def write_file(root: Path, relative_path: str, content: str) -> None:
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_valid_relative_links_pass_with_exit_code_zero(tmp_path: Path, capsys) -> None:
    root = tmp_path / "repo"
    write_file(root, "README.md", "[Guide](documentation/guide.md#start)\n")
    write_file(root, "documentation/guide.md", "[Home](../README.md)\n")

    exit_code = links.main([str(root)])

    assert exit_code == 0
    assert capsys.readouterr().out == ""


def test_broken_link_reports_path_line_and_target(tmp_path: Path, capsys) -> None:
    root = tmp_path / "repo"
    write_file(root, "README.md", "# Title\n\n[Missing](documentation/missing.md)\n")

    exit_code = links.main([str(root)])

    assert exit_code == 1
    assert capsys.readouterr().out == (
        "README.md:3: documentation/missing.md: missing target\n"
    )


def test_links_in_code_fences_are_ignored(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    markdown = (
        "```markdown\n[Missing](missing.md)\n```\n"
        "~~~\n[Missing](other.md)\n~~~\n"
        "[Missing](outside.md)\n"
    )
    write_file(root, "README.md", markdown)

    broken = links.check_repository(root)

    assert [link.target for link in broken] == ["outside.md"]


def test_links_in_inline_code_are_ignored(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    markdown = (
        "Use `[Missing](missing.md)` and ``[Other](other.md)`` here.\n"
        "Then [Broken](broken.md).\n"
    )
    write_file(root, "README.md", markdown)

    broken = links.check_repository(root)

    assert [link.target for link in broken] == ["broken.md"]


def test_anchors_and_external_urls_are_ignored(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    markdown = (
        "[Section](#section)\n"
        "[Guide](documentation/guide.md#missing-anchor)\n"
        "[Web](https://example.com/missing)\n"
        "[Mail](mailto:person@example.com)\n"
        "[Protocol relative](//example.com/missing)\n"
    )
    write_file(root, "README.md", markdown)
    write_file(root, "documentation/guide.md", "# Guide\n")

    broken = links.check_repository(root)

    assert broken == []


def test_path_traversal_outside_the_repository_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    write_file(tmp_path, "outside.md", "# Outside\n")
    write_file(root, "README.md", "[Outside](../outside.md)\n")

    broken = links.check_repository(root)

    assert len(broken) == 1
    assert broken[0].reason == "path escapes repository"


def test_absolute_paths_outside_the_repository_are_rejected(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    outside = tmp_path / "outside.md"
    write_file(tmp_path, "outside.md", "# Outside\n")
    write_file(root, "README.md", f"[Outside]({outside})\n")

    broken = links.check_repository(root)

    assert len(broken) == 1
    assert broken[0].reason == "path escapes repository"


def test_relative_images_and_angle_destinations_are_checked(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    markdown = (
        "![Missing](images/missing.png)\n"
        "[Spaced](<documentation/missing guide.md>)\n"
    )
    write_file(root, "README.md", markdown)

    broken = links.check_repository(root)

    assert [link.target for link in broken] == [
        "images/missing.png",
        "documentation/missing guide.md",
    ]


def test_only_readme_and_documentation_markdown_files_are_checked(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    write_file(root, "README.md", "[Guide](documentation/guide.md)\n")
    write_file(root, "documentation/guide.md", "[Missing](missing.md)\n")
    write_file(root, "other/notes.md", "[Ignored](missing.md)\n")

    broken = links.check_repository(root)

    assert [(link.source, link.target) for link in broken] == [
        ("documentation/guide.md", "missing.md")
    ]


def test_missing_root_directory_reports_usage_error(tmp_path: Path, capsys) -> None:
    exit_code = links.main([str(tmp_path / "missing")])

    assert exit_code == 2
    assert "is not a directory" in capsys.readouterr().err
