# Listens for "Jarvis" with Windows' built-in offline speech recognizer (System.Speech) and prints a WAKE
# line when it hears it. JARVIS's agent runs this only while the JARVIS window is closed; nothing is
# recorded or sent anywhere.
#   -WaveFile path.wav   recognize a recording instead of the microphone (for testing)
param([string]$WaveFile = '')

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$culture = [System.Globalization.CultureInfo]::GetCultureInfo('en-US')
$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine($culture)

# The name on its own (or with a greeting) ...
$names = New-Object System.Speech.Recognition.Choices
$names.Add([string[]]@('jarvis', 'hey jarvis', 'hi jarvis', 'okay jarvis', 'ok jarvis', 'yo jarvis', 'hello jarvis'))
$wake = New-Object System.Speech.Recognition.Grammar((New-Object System.Speech.Recognition.GrammarBuilder($names)))
$wake.Name = 'wake'
$rec.LoadGrammar($wake)
# ... and free speech, so other talk doesn't get forced into "jarvis", and "Jarvis, open Spotify" still counts.
$other = New-Object System.Speech.Recognition.DictationGrammar
$other.Name = 'other'
$rec.LoadGrammar($other)

if ($WaveFile) { $rec.SetInputToWaveFile($WaveFile) } else { $rec.SetInputToDefaultAudioDevice() }
[Console]::Out.WriteLine('READY')
[Console]::Out.Flush()

while ($true) {
    try {
        $r = $rec.Recognize([TimeSpan]::FromSeconds(30))
    } catch {
        if ($WaveFile) { break }  # the recording ran out
        throw  # the microphone went away: exit, and the agent starts the listener again later
    }
    if ($null -eq $r) {
        if ($WaveFile) { break }  # end of the recording
        continue
    }
    $text = $r.Text.ToLowerInvariant()
    $named = ($r.Grammar.Name -eq 'wake' -and $r.Confidence -ge 0.55) -or
             ($r.Grammar.Name -eq 'other' -and $text -match '\b(jarvis|jervis|javis|jarvas)\b')
    if ($named) {
        [Console]::Out.WriteLine(('WAKE {0:N2} {1}' -f $r.Confidence, $text))
    } elseif ($WaveFile) {
        [Console]::Out.WriteLine(('OTHER {0:N2} {1}' -f $r.Confidence, $text))
    }
    [Console]::Out.Flush()
}
