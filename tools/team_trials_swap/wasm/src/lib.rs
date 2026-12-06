use globalsim::{register_course_geometry, PreparedRace};
use std::cell::RefCell;

thread_local! {
    static RACES: RefCell<Vec<PreparedRace>> = const { RefCell::new(Vec::new()) };
    static OUTPUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

fn set_output(output: &[u8]) {
    OUTPUT.with(|buffer| *buffer.borrow_mut() = output.to_vec());
}

fn set_error(error: &str) {
    set_output(error.as_bytes());
}

#[no_mangle]
pub extern "C" fn tt_alloc(length: u32) -> *mut u8 {
    if length == 0 {
        return std::ptr::null_mut();
    }
    Box::into_raw(vec![0u8; length as usize].into_boxed_slice()) as *mut u8
}

/// # Safety
/// `pointer` must be a live buffer returned by `tt_alloc` with this length.
#[no_mangle]
pub unsafe extern "C" fn tt_free(pointer: *mut u8, length: u32) {
    if !pointer.is_null() {
        drop(Box::from_raw(std::ptr::slice_from_raw_parts_mut(
            pointer,
            length as usize,
        )));
    }
}

/// # Safety
/// `pointer` must designate `length` readable bytes for this call.
#[no_mangle]
pub unsafe extern "C" fn tt_register_geometry(
    course_id: i32,
    pointer: *const u8,
    length: u32,
) -> i32 {
    let bytes = std::slice::from_raw_parts(pointer, length as usize);
    match std::str::from_utf8(bytes) {
        Ok(json) => {
            register_course_geometry(course_id, json.to_owned());
            0
        }
        Err(error) => {
            set_error(&error.to_string());
            -1
        }
    }
}

/// # Safety
/// `pointer` must designate `length` readable UTF-8 bytes for this call.
#[no_mangle]
pub unsafe extern "C" fn tt_prepare(pointer: *const u8, length: u32) -> i32 {
    let bytes = std::slice::from_raw_parts(pointer, length as usize);
    let input = match std::str::from_utf8(bytes) {
        Ok(input) => input,
        Err(error) => {
            set_error(&error.to_string());
            return -1;
        }
    };
    match PreparedRace::new(input) {
        Ok(race) => RACES.with(|races| {
            let mut races = races.borrow_mut();
            let Ok(index) = i32::try_from(races.len()) else {
                set_error("Too many prepared races");
                return -1;
            };
            races.push(race);
            index
        }),
        Err(error) => {
            set_error(&error);
            -1
        }
    }
}

#[no_mangle]
pub extern "C" fn tt_run(index: i32, seed: i32) -> i32 {
    RACES.with(|races| {
        let mut races = races.borrow_mut();
        let Some(race) = usize::try_from(index).ok().and_then(|index| races.get_mut(index)) else {
            set_error("Invalid prepared race handle");
            return -1;
        };
        match race.run(seed as i64) {
            Ok(result) => {
                let mut output = String::new();
                result.write_json(&mut output);
                set_output(output.as_bytes());
                0
            }
            Err(error) => {
                set_error(&error);
                -1
            }
        }
    })
}

#[no_mangle]
pub extern "C" fn tt_output_ptr() -> *const u8 {
    OUTPUT.with(|output| output.borrow().as_ptr())
}

#[no_mangle]
pub extern "C" fn tt_output_len() -> u32 {
    OUTPUT.with(|output| output.borrow().len() as u32)
}

#[no_mangle]
pub extern "C" fn tt_reset() {
    RACES.with(|races| races.borrow_mut().clear());
    OUTPUT.with(|output| output.borrow_mut().clear());
}
