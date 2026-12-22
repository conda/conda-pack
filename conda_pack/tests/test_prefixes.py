import io
import os
import tempfile
import zipfile
from unittest.mock import patch

import pytest

from conda_pack.compat import on_win
from conda_pack.prefixes import binary_replace, text_replace, update_prefix


class TestTextReplace:
    """Test the text_replace function for Windows extended-length path handling."""

    def test_basic_text_replacement(self):
        """Test basic placeholder replacement functionality."""
        data = b"#!/usr/bin/env python\nprint('/old/prefix/path')"
        placeholder = "/old/prefix"
        new_prefix = "/new/prefix"

        result = text_replace(data, placeholder, new_prefix)
        expected = b"#!/usr/bin/env python\nprint('/new/prefix/path')"
        assert result == expected

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_windows_extended_length_path_cleanup(self):
        """Test that Windows extended-length paths before the placeholder are cleaned up."""
        placeholder = "/old/prefix"
        new_prefix = "/new/prefix"

        # \\?\ immediately before placeholder gets replaced
        data = b"path=\\\\?\\/old/prefix/lib"
        result = text_replace(data, placeholder, new_prefix)
        assert result == b"path=/new/prefix/lib"

        # //?/ immediately before placeholder gets replaced
        data = b"path=//?//old/prefix/lib"
        result = text_replace(data, placeholder, new_prefix)
        assert result == b"path=/new/prefix/lib"

        # Standalone \\?\ NOT followed by placeholder is preserved
        data = b"path=\\\\?\\C:\\long\\path"
        result = text_replace(data, placeholder, new_prefix)
        assert b'\\\\?\\' in result
        assert result == b"path=\\\\?\\C:\\long\\path"

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_windows_extended_length_path_with_placeholder_replacement(self):
        """Test extended-length path cleanup combined with placeholder replacement."""
        placeholder = "/old/prefix"
        new_prefix = "/new/prefix"

        # Data with both a standard placeholder and an extended-prefix + placeholder
        test_data = (
            b"#!/usr/bin/env python\n"
            b"OLD_PREFIX=/old/prefix\n"
            b"path=\\\\?\\/old/prefix/lib"
        )

        result = text_replace(test_data, placeholder, new_prefix)

        # Placeholder should be replaced everywhere
        assert b'/old/prefix' not in result
        assert b'/new/prefix' in result

        # \\?\ before placeholder should be stripped
        expected = (
            b"#!/usr/bin/env python\n"
            b"OLD_PREFIX=/new/prefix\n"
            b"path=/new/prefix/lib"
        )
        assert result == expected

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_windows_multiple_extended_length_patterns(self):
        """Test that extended-length prefixes NOT followed by the placeholder are preserved."""
        placeholder = "/dummy"
        new_prefix = "/dummy"

        # None of these extended-length prefixes are followed by the placeholder,
        # so they should all be preserved unchanged.
        test_data = (
            b"path1=\\\\?\\C:\\first\\path\n"
            b"path2=//?/D:/second/path\n"
            b"path3=\\\\?\\E:\\third\\path\n"
            b"path4=//?/F:/fourth/path"
        )

        result = text_replace(test_data, placeholder, new_prefix)

        # Extended-length prefixes should be preserved since they don't precede the placeholder
        assert result == test_data

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_windows_source_code_not_corrupted(self):
        """Regression test for issue #461: source code containing \\\\?\\ as a string
        literal should not be corrupted when the placeholder is not present."""
        # Source code containing \\?\ as a string literal (NOT a path prefix)
        test_data = b'and not os.path.abspath(lock_path).startswith("\\\\\\\\?\\\\")'
        placeholder = "C:/old/prefix"
        new_prefix = "C:/new/prefix"
        result = text_replace(test_data, placeholder, new_prefix)
        # The source code should be UNCHANGED since it doesn't contain the placeholder
        assert result == test_data

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_windows_targeted_extended_prefix_replacement(self):
        """Test that extended prefixes adjacent to the placeholder ARE correctly removed."""
        placeholder = "C:/envs/myenv"
        new_prefix = "C:/dest/prefix"

        # Data with \\?\ prefix before the placeholder path
        data = b'path=\\\\?\\C:/envs/myenv/lib/site-packages'
        result = text_replace(data, placeholder, new_prefix)
        assert result == b'path=C:/dest/prefix/lib/site-packages'

        # Data with //?/ prefix before the placeholder path
        data = b'path=//?/C:/envs/myenv/lib/site-packages'
        result = text_replace(data, placeholder, new_prefix)
        assert result == b'path=C:/dest/prefix/lib/site-packages'

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_windows_mixed_extended_and_standard_paths(self):
        """Test a file with BOTH extended-prefix paths AND standard paths with the placeholder."""
        placeholder = "C:/envs/myenv"
        new_prefix = "C:/dest/prefix"
        data = (
            b'line1=//?/C:/envs/myenv/lib\n'
            b'line2=C:/envs/myenv/bin\n'
            b'line3=\\\\?\\C:/envs/myenv/share\n'
        )
        result = text_replace(data, placeholder, new_prefix)
        expected = (
            b'line1=C:/dest/prefix/lib\n'
            b'line2=C:/dest/prefix/bin\n'
            b'line3=C:/dest/prefix/share\n'
        )
        assert result == expected

    @pytest.mark.skipif(on_win, reason="Non-Windows test")
    def test_non_windows_no_extended_length_cleanup(self):
        """Test that extended-length path patterns are preserved on non-Windows."""
        test_data = b"path1=\\\\?\\C:\\long\\path\npath2=//?/D:/long/path"
        placeholder = "/old/prefix"
        new_prefix = "/new/prefix"

        result = text_replace(test_data, placeholder, new_prefix)

        # On non-Windows, extended-length patterns should be preserved
        assert result == test_data

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    @pytest.mark.parametrize(
        "placeholder,new_prefix,shebang_in,shebang_out",
        [
            (
                r"C:\envs\py313",
                "C:/envs/py313",
                b"#!//?/C:/envs/py313\\python.exe\r\n",
                b"#!C:/envs/py313\\python.exe\r\n",
            ),
            (
                r"C:\envs\py313",
                "C:/dest/py313",
                b"#!//?/C:/envs/py313\\python.exe\r\n",
                b"#!C:/dest/py313\\python.exe\r\n",
            ),
            (
                r"C:\envs\py313",
                "C:/dest/py313",
                b"#!\\\\?\\C:/envs/py313\\python.exe\r\n",
                b"#!C:/dest/py313\\python.exe\r\n",
            ),
            (
                r"C:\envs\py313",
                "C:/dest/py313",
                b"#!//?/C:\\envs\\py313\\python.exe\r\n",
                b"#!C:/dest/py313\\python.exe\r\n",
            ),
            (
                r"C:\envs\py313",
                "C:/dest/py313",
                b"#!//?/c:/envs/py313\\python.exe\r\n",
                b"#!C:/dest/py313\\python.exe\r\n",
            ),
            (
                r"C:\envs\py313",
                "C:/dest/py313",
                b"#!C:/envs/py313\\python.exe\r\n",
                b"#!C:/dest/py313\\python.exe\r\n",
            ),
            (
                "C:/envs/py313",
                "C:/dest/py313",
                b"#!\\\\?\\C:\\envs\\py313\\python.exe\r\n",
                b"#!C:/dest/py313\\python.exe\r\n",
            ),
            (
                r"C:\envs\py313",
                "//?/C:/envs/py313",
                b"#!//?/C:/envs/py313\\python.exe\r\n",
                b"#!//?/C:/envs/py313\\python.exe\r\n",
            ),
        ],
    )
    def test_windows_extended_prefix_separator_mismatch(
        self, placeholder, new_prefix, shebang_in, shebang_out
    ):
        """Regression test for #502: extended prefixes and mixed separators in shebangs."""
        data = shebang_in + b"import sys\r\n"
        result = text_replace(data, placeholder, new_prefix)
        assert result == shebang_out + b"import sys\r\n"

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_windows_empty_placeholder_noop(self):
        data = b"#!//?/C:/envs/py313\\python.exe\r\n"
        assert text_replace(data, "", "C:/dest/py313") == data


class TestUpdatePrefix:
    """Test the update_prefix function for Windows extended-length path handling."""

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_powershell_extended_length_prefix_removal(self):
        """Test that PowerShell files have extended-length prefixes removed from any new prefix
        to be added."""
        # Create a temporary PowerShell file
        with tempfile.NamedTemporaryFile(mode='w+b', suffix='.ps1', delete=False) as temp_file:
            temp_file_path = temp_file.name
            temp_file.write(b'$env:PATH = "OLD_PREFIX\\bin"\n')

        try:
            # Test with extended-length prefix that should be removed
            new_prefix_with_extended = "//?/C:/new/prefix"
            placeholder = "OLD_PREFIX"

            with patch('conda_pack.prefixes.replace_prefix') as mock_replace_prefix:
                mock_replace_prefix.return_value = b'$env:PATH = "C:/new/prefix\\bin"\n'

                update_prefix(temp_file_path, new_prefix_with_extended, placeholder, mode='text')

                # Verify replace_prefix was called with the cleaned prefix (no //?/)
                mock_replace_prefix.assert_called_once()
                args = mock_replace_prefix.call_args[0]
                actual_new_prefix = args[3]  # Fourth argument is new_prefix
                assert actual_new_prefix == "C:/new/prefix"
                assert not actual_new_prefix.startswith("//?/")

        finally:
            os.unlink(temp_file_path)

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_powershell_normal_prefix_unchanged(self):
        """Test that PowerShell files with no extended-length path prefixes are processed OK."""
        # Create a temporary PowerShell file
        with tempfile.NamedTemporaryFile(mode='w+b', suffix='.ps1', delete=False) as temp_file:
            temp_file_path = temp_file.name
            temp_file.write(b'$env:PATH = "OLD_PREFIX\\bin"\n')

        try:
            # Test with normal prefix (no extended-length prefix)
            new_prefix_normal = "C:/new/prefix"
            placeholder = "OLD_PREFIX"

            with patch('conda_pack.prefixes.replace_prefix') as mock_replace_prefix:
                mock_replace_prefix.return_value = b'$env:PATH = "C:/new/prefix\\bin"\n'

                update_prefix(temp_file_path, new_prefix_normal, placeholder, mode='text')

                # Verify replace_prefix was called with the unchanged prefix
                mock_replace_prefix.assert_called_once()
                args = mock_replace_prefix.call_args[0]
                actual_new_prefix = args[3]  # Fourth argument is new_prefix
                assert actual_new_prefix == "C:/new/prefix"

        finally:
            os.unlink(temp_file_path)

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_non_powershell_extended_length_prefix_preserved(self):
        """Test that extended-length prefixes are preserved for non-PowerShell files.
        Leave this test in for now, though could be argued that any Windows files with such
        prefixes should be cleaned up -> not clear for now."""
        # Create a temporary Python file
        with tempfile.NamedTemporaryFile(mode='w+b', suffix='.py', delete=False) as temp_file:
            temp_file_path = temp_file.name
            temp_file.write(b'#!/usr/bin/env python\nprint("OLD_PREFIX")\n')

        try:
            # Test with extended-length prefix - should be preserved for non-PS1 files
            new_prefix_with_extended = "//?/C:/new/prefix"
            placeholder = "OLD_PREFIX"

            with patch('conda_pack.prefixes.replace_prefix') as mock_replace_prefix:
                mock_replace_prefix.return_value = (
                    b'#!/usr/bin/env python\n'
                    b'print("//?/C:/new/prefix")\n'
                )

                update_prefix(temp_file_path, new_prefix_with_extended, placeholder, mode='text')

                # Verify replace_prefix called with forward slashes but extended prefix preserved
                mock_replace_prefix.assert_called_once()
                args = mock_replace_prefix.call_args[0]
                actual_new_prefix = args[3]  # Fourth argument is new_prefix
                # Should have forward slashes but keep the //?/ prefix for non-PS1 files
                assert actual_new_prefix == "//?/C:/new/prefix"

        finally:
            os.unlink(temp_file_path)

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    def test_windows_backslash_to_forward_slash_conversion(self):
        """Test that Windows paths are converted to forward slashes in text mode."""
        # Create a temporary file
        with tempfile.NamedTemporaryFile(mode='w+b', suffix='.txt', delete=False) as temp_file:
            temp_file_path = temp_file.name
            temp_file.write(b'PATH=OLD_PREFIX\\bin\n')

        try:
            # Test with backslashes that should be converted to forward slashes
            new_prefix_with_backslashes = "C:\\new\\prefix"
            placeholder = "OLD_PREFIX"

            with patch('conda_pack.prefixes.replace_prefix') as mock_replace_prefix:
                mock_replace_prefix.return_value = b'PATH=C:/new/prefix\\bin\n'

                update_prefix(temp_file_path, new_prefix_with_backslashes, placeholder, mode='text')

                # Verify replace_prefix was called with forward slashes
                mock_replace_prefix.assert_called_once()
                args = mock_replace_prefix.call_args[0]
                actual_new_prefix = args[3]  # Fourth argument is new_prefix
                assert actual_new_prefix == "C:/new/prefix"
                assert "\\" not in actual_new_prefix

        finally:
            os.unlink(temp_file_path)

    @pytest.mark.skipif(on_win, reason="Non-Windows test")
    def test_non_windows_no_path_modifications(self):
        """Test that non-Windows systems don't modify paths."""
        # Create a temporary file
        with tempfile.NamedTemporaryFile(mode='w+b', suffix='.py', delete=False) as temp_file:
            temp_file_path = temp_file.name
            temp_file.write(b'#!/usr/bin/env python\nprint("OLD_PREFIX")\n')

        try:
            # Test with backslashes and extended-length prefix - should be preserved on non-Windows
            new_prefix_windows_style = "\\\\?\\C:\\new\\prefix"
            placeholder = "OLD_PREFIX"

            with patch('conda_pack.prefixes.replace_prefix') as mock_replace_prefix:
                mock_replace_prefix.return_value = (
                    b'#!/usr/bin/env python\nprint("\\\\?\\C:\\new\\prefix")\n'
                )

                update_prefix(temp_file_path, new_prefix_windows_style, placeholder, mode='text')

                # Verify replace_prefix was called with unchanged prefix
                mock_replace_prefix.assert_called_once()
                args = mock_replace_prefix.call_args[0]
                actual_new_prefix = args[3]  # Fourth argument is new_prefix
                assert actual_new_prefix == "\\\\?\\C:\\new\\prefix"

        finally:
            os.unlink(temp_file_path)

    def test_binary_mode_no_path_modifications(self):
        """Test that binary mode doesn't trigger Windows path modifications."""
        # Create a temporary file
        with tempfile.NamedTemporaryFile(mode='w+b', suffix='.exe', delete=False) as temp_file:
            temp_file_path = temp_file.name
            temp_file.write(b'\x00OLD_PREFIX\x00\x00\x00')

        try:
            # Test with extended-length prefix in binary mode - should not be modified
            new_prefix_with_extended = "//?/C:/new/prefix"
            placeholder = "OLD_PREFIX"

            with patch('conda_pack.prefixes.replace_prefix') as mock_replace_prefix:
                mock_replace_prefix.return_value = b'\x00//?/C:/new/prefix\x00'

                update_prefix(temp_file_path, new_prefix_with_extended, placeholder, mode='binary')

                # Verify replace_prefix was called with unchanged prefix (no path modifications in
                # binary mode)
                mock_replace_prefix.assert_called_once()
                args = mock_replace_prefix.call_args[0]
                actual_new_prefix = args[3]  # Fourth argument is new_prefix
                assert actual_new_prefix == "//?/C:/new/prefix"

        finally:
            os.unlink(temp_file_path)


class TestBinaryReplace:
    """Test binary_replace for distlib console launcher shebangs."""

    @pytest.mark.skipif(not on_win, reason="Windows-specific test")
    @pytest.mark.parametrize(
        "shebang_prefix",
        [
            b"#!//?/C:/envs/py313\\python.exe\r\n",
            b"#!\\\\?\\C:\\envs\\py313\\python.exe\r\n",
            b"#!C:/envs/py313\\python.exe\r\n",
            b"#!C:\\envs\\py313\\python.exe\r\n",
        ],
    )
    def test_windows_pyzzer_shebang_extended_prefix(self, shebang_prefix):
        """Distlib binary launchers also strip extended-length prefixes regardless of slashes."""
        launcher = b"MZ" + b"\x00" * 32
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w") as zf:
            zf.writestr("__main__.py", "print('ok')\n")
        payload = zip_buf.getvalue()

        exe_data = launcher + shebang_prefix + payload
        result = binary_replace(exe_data, rb"C:\envs\py313", rb"C:\dest\py313")
        assert result == launcher + b"#!c:\\dest\\py313\\python.exe\r\n" + payload
