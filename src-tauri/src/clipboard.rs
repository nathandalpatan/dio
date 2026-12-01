use crate::model::{normalize_with, Limits, Selection};
use std::{
    mem::size_of,
    ptr::copy_nonoverlapping,
    thread::sleep,
    time::{Duration, Instant},
};
use windows::Win32::{
    Foundation::{CloseHandle, GlobalFree, HANDLE, HGLOBAL, HWND},
    System::{
        DataExchange::{
            CloseClipboard, CountClipboardFormats, EmptyClipboard, EnumClipboardFormats,
            GetClipboardData, GetClipboardOwner, GetClipboardSequenceNumber,
            IsClipboardFormatAvailable, OpenClipboard, SetClipboardData,
        },
        Memory::{GlobalAlloc, GlobalLock, GlobalSize, GlobalUnlock, GMEM_MOVEABLE},
        Threading::{OpenProcess, QueryFullProcessImageNameW, PROCESS_QUERY_LIMITED_INFORMATION},
    },
    UI::{
        Input::KeyboardAndMouse::{
            GetAsyncKeyState, MapVirtualKeyW, SendInput, INPUT, INPUT_0, INPUT_KEYBOARD,
            KEYBDINPUT, KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, MAPVK_VK_TO_VSC, VIRTUAL_KEY, VK_C,
            VK_CONTROL, VK_INSERT, VK_LWIN, VK_MENU, VK_RWIN, VK_SHIFT,
        },
        WindowsAndMessaging::{GetClassNameW, GetForegroundWindow, GetWindowThreadProcessId},
    },
};

struct OpenedClipboard;
impl OpenedClipboard {
    /// Clipboard listeners, such as clipboard history, briefly open the clipboard after every
    /// change, so a busy clipboard is retried instead of failing the capture.
    unsafe fn new(owner: HWND) -> Result<Self, String> {
        let deadline = Instant::now() + Duration::from_millis(250);
        loop {
            match OpenClipboard(Some(owner)) {
                Ok(()) => return Ok(Self),
                Err(e) if Instant::now() >= deadline => {
                    return Err(format!("Clipboard unavailable: {e}"))
                }
                Err(_) => sleep(Duration::from_millis(5)),
            }
        }
    }
}
impl Drop for OpenedClipboard {
    fn drop(&mut self) {
        unsafe {
            let _ = CloseClipboard();
        }
    }
}

struct SavedHandle(HGLOBAL);
impl Drop for SavedHandle {
    fn drop(&mut self) {
        unsafe {
            let _ = GlobalFree(Some(self.0));
        }
    }
}

type ClipboardBackup = Vec<(u32, Vec<u8>)>;

pub const TERMINAL_NO_SELECTION: &str = "The terminal has no selection.";

fn restorable_format(format: u32) -> bool {
    !matches!(
        format,
        0 | 2 | 3 | 9 | 14 | 0x80 | 0x82 | 0x83 | 0x8e | 0x200..=0x3ff
    )
}

fn synthesized_image_format(format: u32, has_dib: bool) -> bool {
    has_dib && matches!(format, 2 | 9)
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum CopyKey {
    C,
    Insert,
}

/// Ctrl+C interrupts terminal programs, so Windows Terminal receives Ctrl+Insert, which only
/// copies. The classic console is refused: its clipboard owner is not the window's process,
/// so DIO could not verify and restore the clipboard.
fn copy_key(class: &str, process: &str) -> Result<CopyKey, String> {
    if class.eq_ignore_ascii_case("CASCADIA_HOSTING_WINDOW_CLASS")
        || matches!(
            process,
            "windowsterminal.exe" | "wt.exe" | "openconsole.exe"
        )
    {
        return Ok(CopyKey::Insert);
    }
    if class.eq_ignore_ascii_case("ConsoleWindowClass")
        || matches!(
            process,
            "conhost.exe" | "cmd.exe" | "powershell.exe" | "pwsh.exe" | "bash.exe" | "wsl.exe"
        )
    {
        return Err("DIO can't read selections in the classic console. Use Windows Terminal or select the text elsewhere.".into());
    }
    Ok(CopyKey::C)
}

unsafe fn source_process(window: HWND) -> Result<u32, String> {
    let mut pid = 0;
    GetWindowThreadProcessId(window, Some(&mut pid));
    if pid == 0 {
        Err("Cannot identify the selected application.".into())
    } else {
        Ok(pid)
    }
}

unsafe fn safe_source(window: HWND) -> Result<(u32, CopyKey), String> {
    if window.0.is_null() || GetForegroundWindow() != window {
        return Err("The selected application lost focus.".into());
    }
    let (pid, class, process) = identify(window)?;
    Ok((pid, copy_key(&class, &process)?))
}

/// The window's process id, class name and lowercase executable name.
unsafe fn identify(window: HWND) -> Result<(u32, String, String), String> {
    let mut class = [0u16; 256];
    let len = GetClassNameW(window, &mut class);
    if len == 0 {
        return Err("Cannot identify the selected application.".into());
    }
    let class = String::from_utf16_lossy(&class[..len as usize]);
    let pid = source_process(window)?;
    let process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
        .map_err(|e| format!("Cannot inspect selected application: {e}"))?;
    let mut path = [0u16; 1024];
    let mut len = path.len() as u32;
    let query = QueryFullProcessImageNameW(
        process,
        Default::default(),
        windows::core::PWSTR(path.as_mut_ptr()),
        &mut len,
    );
    let _ = CloseHandle(process);
    query.map_err(|e| format!("Cannot inspect selected application: {e}"))?;
    let name = String::from_utf16_lossy(&path[..len as usize]).to_ascii_lowercase();
    let process = name.rsplit('\\').next().unwrap_or(&name).to_owned();
    Ok((pid, class, process))
}

/// Names the window's app for the capture log, such as `discord.exe (Chrome_WidgetWin_1)`.
pub fn describe(window: isize) -> String {
    match unsafe { identify(HWND(window as *mut _)) } {
        Ok((_, class, process)) => format!("{process} ({class})"),
        Err(error) => error,
    }
}

unsafe fn snapshot(owner: HWND) -> Result<(u32, ClipboardBackup), String> {
    let _open = OpenedClipboard::new(owner)?;
    let count = CountClipboardFormats();
    if !(0..=64).contains(&count) {
        return Err("Clipboard formats cannot be safely preserved.".into());
    }
    let mut available = Vec::with_capacity(count as usize);
    let mut format = 0;
    for _ in 0..count {
        format = EnumClipboardFormats(format);
        if format == 0 {
            return Err("Clipboard formats cannot be enumerated.".into());
        }
        available.push(format);
    }
    let has_dib = available.contains(&8) || available.contains(&17);
    let mut formats = Vec::with_capacity(available.len());
    let mut total = 0usize;
    for format in available {
        // Windows can recreate bitmap and palette views from a preserved DIB.
        if synthesized_image_format(format, has_dib) {
            continue;
        }
        // GDI handles and owner-managed/private formats cannot be copied as HGLOBAL data.
        if !restorable_format(format) {
            return Err("Clipboard formats cannot be safely preserved.".into());
        }
        let handle =
            GetClipboardData(format).map_err(|e| format!("Clipboard format unavailable: {e}"))?;
        let size = GlobalSize(HGLOBAL(handle.0));
        total = total.saturating_add(size);
        if size == 0 || total > 32 * 1024 * 1024 {
            return Err("Clipboard formats cannot be safely preserved.".into());
        }
        let pointer = GlobalLock(HGLOBAL(handle.0));
        if pointer.is_null() {
            return Err("Clipboard format cannot be read.".into());
        }
        let bytes = std::slice::from_raw_parts(pointer as *const u8, size).to_vec();
        let _ = GlobalUnlock(HGLOBAL(handle.0));
        formats.push((format, bytes));
    }
    let sequence = GetClipboardSequenceNumber();
    if sequence == 0 {
        return Err("Clipboard change tracking is unavailable.".into());
    }
    Ok((sequence, formats))
}

fn key(vk: VIRTUAL_KEY, up: bool) -> INPUT {
    INPUT {
        r#type: INPUT_KEYBOARD,
        Anonymous: INPUT_0 {
            // Real scan codes, plus the extended flag for Insert, so apps that match key
            // bindings on scan codes (such as Windows Terminal) see the same input as a keyboard.
            ki: KEYBDINPUT {
                wVk: vk,
                wScan: unsafe { MapVirtualKeyW(vk.0 as u32, MAPVK_VK_TO_VSC) } as u16,
                dwFlags: if up {
                    KEYEVENTF_KEYUP
                } else {
                    Default::default()
                } | if vk == VK_INSERT {
                    KEYEVENTF_EXTENDEDKEY
                } else {
                    Default::default()
                },
                ..Default::default()
            },
        },
    }
}

unsafe fn copy_selection(window: HWND, sequence: u32, copy: CopyKey) -> Result<(), String> {
    let copy = match copy {
        CopyKey::C => VK_C,
        CopyKey::Insert => VK_INSERT,
    };
    let deadline = Instant::now() + Duration::from_secs(1);
    while [VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN, VK_RWIN, copy]
        .iter()
        .any(|vk| GetAsyncKeyState(vk.0 as i32) < 0)
    {
        if Instant::now() >= deadline {
            return Err("Shortcut keys are still held.".into());
        }
        sleep(Duration::from_millis(5));
    }
    if GetForegroundWindow() != window || GetClipboardSequenceNumber() != sequence {
        return Err("The selection or clipboard changed.".into());
    }
    let inputs = [
        key(VK_CONTROL, false),
        key(copy, false),
        key(copy, true),
        key(VK_CONTROL, true),
    ];
    if SendInput(&inputs, size_of::<INPUT>() as i32) != inputs.len() as u32 {
        let release = [key(copy, true), key(VK_CONTROL, true)];
        let _ = SendInput(&release, size_of::<INPUT>() as i32);
        return Err("Copy input was blocked.".into());
    }
    Ok(())
}

unsafe fn clipboard_text(limits: Limits) -> Result<String, String> {
    let handle = GetClipboardData(13).map_err(|_| "Copy did not provide text.".to_string())?;
    let size = GlobalSize(HGLOBAL(handle.0));
    // Some apps (Adobe Acrobat) allocate an odd byte count; the text ends at its NUL.
    if size < 2 {
        return Err("Copied text is invalid.".into());
    }
    let pointer = GlobalLock(HGLOBAL(handle.0));
    if pointer.is_null() {
        return Err("Copied text cannot be read.".into());
    }
    let chars = std::slice::from_raw_parts(
        pointer as *const u16,
        (size / 2).min(limits.max_chars.saturating_mul(2) + 2),
    );
    let end = chars.iter().position(|&c| c == 0);
    let text = end.and_then(|end| String::from_utf16(&chars[..end]).ok());
    let _ = GlobalUnlock(HGLOBAL(handle.0));
    normalize_with(&text.ok_or("Copied text is invalid or too long.")?, limits)
}

unsafe fn restore(owner: HWND, expected: u32, formats: ClipboardBackup) -> Result<(), String> {
    let _open = OpenedClipboard::new(owner)?;
    if GetClipboardSequenceNumber() != expected {
        return Err("Clipboard changed again; leaving newer contents intact.".into());
    }
    let mut saved = Vec::with_capacity(formats.len());
    for (format, bytes) in formats {
        let handle = GlobalAlloc(GMEM_MOVEABLE, bytes.len())
            .map_err(|e| format!("Clipboard backup allocation failed: {e}"))?;
        let pointer = GlobalLock(handle);
        if pointer.is_null() {
            let _ = GlobalFree(Some(handle));
            return Err("Clipboard backup allocation failed.".into());
        }
        copy_nonoverlapping(bytes.as_ptr(), pointer as *mut u8, bytes.len());
        let _ = GlobalUnlock(handle);
        saved.push((format, SavedHandle(handle)));
    }
    EmptyClipboard().map_err(|e| format!("Clipboard restore failed: {e}"))?;
    let mut error = None;
    for (format, handle) in saved {
        if error.is_none() {
            let raw = handle.0;
            if let Err(e) = SetClipboardData(format, Some(HANDLE(raw.0))) {
                error = Some(format!("Clipboard restore failed: {e}"));
            } else {
                std::mem::forget(handle);
            }
        }
    }
    error.map_or(Ok(()), Err)
}

/// Copies the selection and restores the previous clipboard. A failed restore is returned
/// beside the text instead of failing the capture, since the copy already replaced the clipboard.
pub fn capture(
    foreground: isize,
    owner: isize,
    limits: Limits,
    terminal: bool,
) -> Result<(Selection, Option<String>), String> {
    unsafe {
        let window = HWND(foreground as *mut _);
        let owner = HWND(owner as *mut _);
        if owner.0.is_null() {
            return Err("Popup window is unavailable.".into());
        }
        let (pid, copy) = safe_source(window)?;
        let copy = if terminal { CopyKey::Insert } else { copy };
        let (sequence, formats) = snapshot(owner)?;
        copy_selection(window, sequence, copy)?;
        // Some apps (Adobe Acrobat) fill the clipboard in several steps, adding the text last,
        // so wait for the text itself. A copy that never adds it is still restored below.
        let deadline = Instant::now() + Duration::from_millis(1000);
        let mut changed = sequence;
        let mut last_change = Instant::now();
        loop {
            let current = GetClipboardSequenceNumber();
            if current != sequence {
                if current != changed {
                    changed = current;
                    last_change = Instant::now();
                }
                if last_change.elapsed() >= Duration::from_millis(20)
                    && IsClipboardFormatAvailable(13).is_ok()
                {
                    break;
                }
            }
            if Instant::now() >= deadline {
                if changed == sequence {
                    // Windows Terminal copies nothing when it has no selection of its own, which
                    // happens when an app such as Claude Code handles the mouse itself.
                    return Err(if copy == CopyKey::Insert {
                        TERMINAL_NO_SELECTION.into()
                    } else {
                        "Copy timed out.".into()
                    });
                }
                break;
            }
            sleep(Duration::from_millis(5));
        }
        let (result, copied_sequence, source_owned) = (|| {
            if GetForegroundWindow() != window {
                return Err("The selected application lost focus.".into());
            }
            let _open = OpenedClipboard::new(owner)?;
            // Some apps, such as Adobe Acrobat, copy without an owner window. The change still
            // followed DIO's copy keystroke while the app kept focus, so it is attributed to it.
            let source_owned = match GetClipboardOwner() {
                Ok(clipboard_owner) => source_process(clipboard_owner)? == pid,
                Err(_) => true,
            };
            if GetClipboardSequenceNumber() != changed || !source_owned {
                return Err("Clipboard changed outside the selected application.".into());
            }
            let text = clipboard_text(limits);
            Ok((text, GetClipboardSequenceNumber(), source_owned))
        })()
        .unwrap_or_else(|error| (Err(error), 0, false));
        let restore_error = if source_owned {
            restore(owner, copied_sequence, formats).err()
        } else {
            None
        };
        result.map(|text| (Selection { text, bounds: None }, restore_error))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn terminals_never_receive_ctrl_c() {
        assert_eq!(copy_key("Notepad", "notepad.exe"), Ok(CopyKey::C));
        assert_eq!(copy_key("Chrome_WidgetWin_1", "code.exe"), Ok(CopyKey::C));
        assert_eq!(
            copy_key("CASCADIA_HOSTING_WINDOW_CLASS", "windowsterminal.exe"),
            Ok(CopyKey::Insert)
        );
        assert_eq!(copy_key("Other", "openconsole.exe"), Ok(CopyKey::Insert));
        assert!(copy_key("ConsoleWindowClass", "conhost.exe").is_err());
        assert!(copy_key("Other", "pwsh.exe").is_err());
    }
    #[test]
    fn preserves_global_memory_formats_only() {
        assert!(restorable_format(13)); // Unicode text
        assert!(restorable_format(15)); // File drop list
        assert!(restorable_format(0xc000)); // Registered format, such as HTML
        for format in [2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8e, 0x200, 0x300] {
            assert!(!restorable_format(format));
        }
    }
    #[test]
    fn dib_backup_covers_synthesized_bitmap_formats() {
        assert!(synthesized_image_format(2, true));
        assert!(synthesized_image_format(9, true));
        assert!(!synthesized_image_format(2, false));
        assert!(!synthesized_image_format(14, true));
    }
    #[test]
    #[ignore = "opens the real clipboard"]
    fn waits_for_a_busy_clipboard() {
        let (opened, wait) = std::sync::mpsc::channel();
        let holder = std::thread::spawn(move || unsafe {
            OpenClipboard(Some(crate::native::message_window())).unwrap();
            opened.send(()).unwrap();
            sleep(Duration::from_millis(100));
            CloseClipboard().unwrap();
        });
        wait.recv().unwrap();
        let started = Instant::now();
        let clipboard = unsafe { OpenedClipboard::new(crate::native::message_window()) };
        assert!(clipboard.is_ok());
        assert!(started.elapsed() >= Duration::from_millis(50));
        drop(clipboard);
        holder.join().unwrap();
    }
}
