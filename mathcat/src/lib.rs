//! MathCAT as a WebAssembly module with no imports, so any WebAssembly host
//! can run it: wasmtime from Python, or a JavaScript runtime.
//!
//! The host writes UTF-8 text into memory obtained from `alloc` (the call
//! takes ownership of it), calls one of the functions below, and reads the
//! result from `result_ptr`/`result_len`. A non-zero status means the result
//! is an error message.
use libmathcat::interface::{
    errors_to_string, get_spoken_text, get_supported_languages, get_version, set_mathml,
    set_preference, set_rules_dir,
};
use std::cell::RefCell;

thread_local!(static RESULT: RefCell<String> = const { RefCell::new(String::new()) });

fn take_input(ptr: *mut u8, len: usize) -> String {
    let bytes = unsafe { Vec::from_raw_parts(ptr, len, len) };
    String::from_utf8_lossy(&bytes).into_owned()
}

fn finish(result: libmathcat::errors::Result<String>) -> i32 {
    let (text, status) = match result {
        Ok(text) => (text, 0),
        Err(e) => (errors_to_string(&e), -1),
    };
    RESULT.with(|r| *r.borrow_mut() = text);
    status
}

#[unsafe(no_mangle)]
pub extern "C" fn alloc(len: usize) -> *mut u8 {
    let mut buf = Vec::with_capacity(len);
    let ptr = buf.as_mut_ptr();
    std::mem::forget(buf);
    ptr
}

#[unsafe(no_mangle)]
pub extern "C" fn result_ptr() -> *const u8 {
    RESULT.with(|r| r.borrow().as_ptr())
}

#[unsafe(no_mangle)]
pub extern "C" fn result_len() -> usize {
    RESULT.with(|r| r.borrow().len())
}

/// MathCAT's version.
#[unsafe(no_mangle)]
pub extern "C" fn version() -> i32 {
    finish(Ok(get_version()))
}

/// Space-separated language codes MathCAT has speech rules for.
#[unsafe(no_mangle)]
pub extern "C" fn languages() -> i32 {
    finish(set_rules_dir("Rules").and_then(|_| get_supported_languages()).map(|l| l.join(" ")))
}

/// Selects the language for `speak`; must be one of `languages`.
#[unsafe(no_mangle)]
pub extern "C" fn set_language(ptr: *mut u8, len: usize) -> i32 {
    let language = take_input(ptr, len);
    finish(
        set_rules_dir("Rules")
            .and_then(|_| set_preference("Language", &language))
            .and_then(|_| set_preference("SpeechStyle", "ClearSpeak"))
            .and_then(|_| set_preference("TTS", "None"))
            .map(|_| String::new()),
    )
}

/// Speech for one MathML `<math>` element.
#[unsafe(no_mangle)]
pub extern "C" fn speak(ptr: *mut u8, len: usize) -> i32 {
    let mathml = take_input(ptr, len);
    finish(set_mathml(&mathml).and_then(|_| get_spoken_text()))
}
