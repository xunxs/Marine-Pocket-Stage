-- Used in a clean hosted VM only. Never send a keystroke or click Allow.
on run argv
  set expectedPID to (item 1 of argv) as integer
  with timeout of 5 seconds
    tell application "System Events"
      if expectedPID > 0 then
        set activeApp to first application process whose frontmost is true
        if (unix id of activeApp) is not expectedPID or name of activeApp is not "REAPER" then return "Wrong foreground PID"
      end if
      if not (exists application process "SecurityAgent") then return "No SecurityAgent"
      tell application process "SecurityAgent"
        set n to (count of windows)
        if expectedPID is 0 then
          if n is not 0 then error "Existing permission window"
          return "Initial dialog check OK"
        end if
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
