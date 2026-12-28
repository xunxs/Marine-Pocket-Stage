-- Used in a clean hosted VM only. Never send a keystroke or click Allow.
on run argv
  set expectedPID to (item 1 of argv) as integer
  -- A cold System Events launch can exceed five seconds. This check is
  -- read-only and runs before REAPER starts. Keep Cancel time-bounded.
  if expectedPID is 0 then
    with timeout of 45 seconds
      tell application "System Events"
        if exists application process "SecurityAgent" then
          tell application process "SecurityAgent"
            if (count of windows) is not 0 then error "Existing permission window"
          end tell
        end if
      end tell
    end timeout
    return "Initial dialog check OK"
  end if
  if expectedPID < 2 then error "Invalid REAPER PID"
  with timeout of 5 seconds
    tell application "System Events"
      set activeApp to first application process whose frontmost is true
      if (unix id of activeApp) is not expectedPID or name of activeApp is not "REAPER" then return "Wrong foreground PID"
      if not (exists application process "SecurityAgent") then return "No SecurityAgent"
      tell application process "SecurityAgent"
        set n to (count of windows)
        if n is not 1 then return "No unique SecurityAgent window"
        set dlg to front window
        set cancelTarget to value of attribute "AXCancelButton" of dlg
        if role of cancelTarget is "AXButton" and enabled of cancelTarget then
          click cancelTarget
          return "Declined the optional REAPER installation"
        end if
      end tell
    end tell
  end timeout
  return "No system Cancel action"
end run
