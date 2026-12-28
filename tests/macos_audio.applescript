-- Only the fresh REAPER PID, already sampled in Init_Audio / NSRunAlertPanel.
-- Never accept a request for permission or change any audio settings.
on run argv
  set hostPID to (item 1 of argv) as integer
  with timeout of 5 seconds
    tell application "System Events"
      set matchedApp to first application process whose unix id is hostPID
      tell matchedApp
        if name is not "REAPER" then error "Not REAPER"
        set dlg to front window
        set hasAudioText to false
        set declineBtn to missing value
        repeat with elem in (entire contents of dlg)
          try
            if role of elem is "AXStaticText" then
              set captionText to (value of elem) as string
              if captionText contains "audio" then set hasAudioText to true
            else if role of elem is "AXButton" then
              set buttonName to (name of elem) as string
              log ("Audio startup choice " & buttonName)
              if buttonName is "No" or buttonName is "Cancel" then set declineBtn to contents of elem
            end if
          end try
        end repeat
        if hasAudioText and declineBtn is not missing value then
          click declineBtn
          return "Declined opening the audio device settings"
        end if
      end tell
    end tell
  end timeout
  return "Unrecognized audio dialog"
end run
