<#
.SYNOPSIS
  Imports the stock Rugby 08 roster into Rugby 08 Revival as your own edits.

.DESCRIPTION
  Standalone: needs only Windows PowerShell 5.1 (built into Windows 10/11) and
  the program folder (R08Revival.exe, mod_data, user_data). Nothing of the data
  pack is changed: every player and team goes to user_data\edits, like a save in
  the editors, and can be reverted there.

  - The stock roster (app_data\assets\templates\roster.rdf) is read: 2001 players,
    the squads of its teams.
  - A stock player is matched by name (surname + initial, birth year, position,
    nationality) with the mod's players. A match gets a season of its own (2007
    by default) and keeps the mod's name and birth date. No match: a new player.
  - A stock team is linked to the mod team of the same name (it gets the season,
    copied from its latest one, with the stock squad) or created. New teams have
    no kits, logos or banners yet.
  - Placeholder teams (Backup 1-3, Team 1-3, Free Agents) are left out.
  - Running it again changes nothing more: everything matches the first import.

  Close Rugby 08 Revival first. Run from the program folder:

    powershell -ExecutionPolicy Bypass -File .\import_stock_roster.ps1
    powershell -ExecutionPolicy Bypass -File .\import_stock_roster.ps1 -DryRun
    powershell -ExecutionPolicy Bypass -File .\import_stock_roster.ps1 -Season 2008 -Yes
    powershell -ExecutionPolicy Bypass -File .\import_stock_roster.ps1 -Roster "C:\x\other.rdf"

.PARAMETER Roster   A .rdf (or .ros) roster file. Default: the stock one.
.PARAMETER Season   The season the roster is imported as. Default 2007.
.PARAMETER Root     The program folder. Default: the folder of this script.
.PARAMETER DryRun   Count what would change, write nothing.
.PARAMETER Yes      Do not ask before writing.
#>
[CmdletBinding()]
param(
  [string]$Roster = '',
  [string]$Season = '2007',
  [string]$Root = '',
  [switch]$DryRun,
  [switch]$Yes
)

$ErrorActionPreference = 'Stop'
if (-not $Root) { $Root = $PSScriptRoot }
if (-not $Root) { $Root = (Get-Location).Path }

# ---------------------------------------------------------------- layout
if (Test-Path (Join-Path $Root 'mod_data\teams')) {              # released build
  $ModDir = Join-Path $Root 'mod_data'
  $Assets = Join-Path $Root 'app_data\assets'
} elseif (Test-Path (Join-Path $Root 'data\teams')) {            # source checkout
  $ModDir = Join-Path $Root 'data'
  $Assets = Join-Path $Root 'src\assets'
} else {
  throw "No mod_data\teams in $Root : put this script in the Rugby 08 Revival folder (or use -Root)."
}
$UserDir = Join-Path $Root 'user_data'
$EditsDir = Join-Path $UserDir 'edits'
if (-not $Roster) { $Roster = Join-Path $Assets 'templates\roster.rdf' }
$TeamsCsv = Join-Path $Assets 'stock_game\teams.csv'
$FacesJson = Join-Path $Assets 'stock_game\faces.json'
foreach ($f in @($Roster, $TeamsCsv)) {
  if (-not (Test-Path $f)) { throw "File not found: $f" }
}
if ($Season -notmatch '^\d{4}$') { throw "Season must be a year, like 2007." }
$SeasonInt = [int]$Season

if (Get-Process -Name 'R08Revival' -ErrorAction SilentlyContinue) {
  throw 'Rugby 08 Revival is running: close it first, then run this again.'
}
$prefs = Join-Path $UserDir 'user_prefs.ini'
if ((Test-Path $prefs) -and ((Get-Content $prefs -Raw) -match '(?im)^\s*use_edits\s*=\s*false')) {
  throw 'Your edits are turned off (Settings in the mod). Turn them on, then run this again.'
}

# ---------------------------------------------------------------- json
Add-Type -AssemblyName System.Web.Extensions
$Js = New-Object System.Web.Script.Serialization.JavaScriptSerializer
$Js.MaxJsonLength = [int]::MaxValue
$Js.RecursionLimit = 500
$Utf8 = New-Object System.Text.UTF8Encoding($false)

function Read-Json([string]$path) {
  return $Js.DeserializeObject([IO.File]::ReadAllText($path, [Text.Encoding]::UTF8))
}
function Copy-Obj($o) { return $Js.DeserializeObject($Js.Serialize($o)) }
function New-Dict { return New-Object 'System.Collections.Generic.Dictionary[string,object]' }
function New-List { return New-Object 'System.Collections.Generic.List[object]' }
function Has($d, [string]$k) { return ($null -ne $d) -and $d.ContainsKey($k) }
function V($d, [string]$k) { if (Has $d $k) { return $d[$k] } else { return $null } }
function S($d, [string]$k) { $v = V $d $k; if ($null -eq $v) { return '' } else { return [string]$v } }
function Sorted-Keys($d) {
  $keys = [string[]]@($d.Keys)
  [Array]::Sort($keys, [StringComparer]::Ordinal)
  return ,$keys
}
function Write-Json([string]$path, $obj) {
  $dir = Split-Path $path
  if (-not (Test-Path $dir)) { [void](New-Item -ItemType Directory -Path $dir -Force) }
  $tmp = "$path.tmp"
  [IO.File]::WriteAllText($tmp, $Js.Serialize($obj), $Utf8)
  Move-Item -LiteralPath $tmp -Destination $path -Force
}

# ---------------------------------------------------------------- names
$PARTICLES = @{}
foreach ($p in 'de','du','des','del','della','di','da','dos','van','von','der','den','ten','ter','le','la','el','al','mac','mc','o','st','san') { $PARTICLES[$p] = $true }

function Fold([string]$text) {
  if (-not $text) { return '' }
  $sb = New-Object System.Text.StringBuilder
  foreach ($c in $text.Normalize([Text.NormalizationForm]::FormKD).ToCharArray()) {
    if ([Globalization.CharUnicodeInfo]::GetUnicodeCategory($c) -ne [Globalization.UnicodeCategory]::NonSpacingMark) {
      [void]$sb.Append($c)
    }
  }
  return ($sb.ToString().ToLowerInvariant() -replace '[^a-z0-9]', '')
}

function Parse-Name([string]$raw) {
  $star = $raw.Contains('^')
  $text = $raw.Replace('^', ' ').Trim()
  if ($text.Contains(',')) {
    $i = $text.IndexOf(',')
    $text = $text.Substring($i + 1).Trim() + ' ' + $text.Substring(0, $i).Trim()
  }
  $text = [regex]::Replace($text, '\b([A-Za-z]|[A-Z]{2,3})\.(?=\S)', '$1. ')
  $tokens = @($text -split '\s+' | Where-Object { $_ -ne '' })
  $given = @()
  $surname = ''
  if ($tokens.Count -eq 0) {
    $surname = ''
  } elseif ($tokens.Count -eq 1) {
    $surname = $tokens[0].TrimEnd('.')
  } elseif ($tokens.Count -eq 2 -and [regex]::IsMatch($tokens[1], '^[A-Za-z]\.?$') -and $tokens[0].Length -gt 2) {
    $given = @($tokens[1])
    $surname = $tokens[0]
  } else {
    $start = $tokens.Count - 1
    for ($i = 0; $i -lt $tokens.Count - 1; $i++) {
      if ($PARTICLES.ContainsKey((Fold $tokens[$i]))) { $start = $i; break }
    }
    $g = New-List
    for ($i = 0; $i -lt $start; $i++) { [void]$g.Add($tokens[$i].TrimEnd('.')) }
    $given = @($g)
    $s = New-List
    for ($i = $start; $i -lt $tokens.Count; $i++) { [void]$s.Add($tokens[$i]) }
    $surname = ($s -join ' ')
  }
  $initial = ''
  if ($given.Count -gt 0) {
    $f = Fold $given[0]
    if ($f.Length -gt 0) { $initial = $f.Substring(0, 1) }
  }
  $parts = @([regex]::Split($surname, '[\s.\-_]+') | Where-Object { $_ -ne '' })
  $last = ''
  if ($parts.Count -gt 0) { $last = Fold $parts[$parts.Count - 1] }
  return [pscustomobject]@{ Given = $given; Surname = $surname; Key = (Fold $surname); Initial = $initial; Last = $last; Star = $star }
}

function Display-Surname($parsed) {
  $s = $parsed.Surname.Trim()
  if (($s -ceq $s.ToUpperInvariant()) -and ($s -cne $s.ToLowerInvariant()) -and $s.Length -gt 3) {
    $words = New-List
    foreach ($w in @($s.ToLowerInvariant() -split ' ' | Where-Object { $_ -ne '' })) {
      if ($PARTICLES.ContainsKey((Fold $w))) { [void]$words.Add($w) }
      else { [void]$words.Add($w.Substring(0, 1).ToUpperInvariant() + $w.Substring(1)) }
    }
    $s = ($words -join ' ')
    $s = [regex]::Replace($s, "(?<=[-'])([a-z])", { param($m) $m.Groups[1].Value.ToUpperInvariant() })
  }
  return $s
}

function Game-Name([string]$initial, [string]$surname, [bool]$star) {
  $initial = $initial.ToUpperInvariant()
  $prefix = ''
  if ($star) { $prefix = '^' }
  $head = ''
  if ($initial) { $head = "$initial. " }
  $name = "$prefix$head$surname"
  $bytes = $Utf8.GetBytes($name)
  if ($bytes.Length -le 14) { return $name }
  $cut = $Utf8.GetString($bytes, 0, 14).Replace([string][char]0xFFFD, '')
  return $cut.TrimEnd()
}

# The names a stored mod player answers to (cached).
$NameCache = @{}
function Record-Names([string]$pl, $rec) {
  if ($NameCache.ContainsKey($pl)) { return ,$NameCache[$pl] }
  $first = (S $rec 'first_name').Trim()
  $last = (S $rec 'last_name').Trim()
  $cands = New-List
  [void]$cands.Add((S $rec 'display_name'))
  if ($last) {
    [void]$cands.Add(("$first $last").Trim())
    if ($first) { [void]$cands.Add($first.Substring(0, 1) + '. ' + $last) }
  }
  $seen = @{}
  $out = New-List
  foreach ($c in $cands) {
    $p = Parse-Name $c
    $key = $p.Initial + '|' + $p.Key
    if ($p.Key -and -not $seen.ContainsKey($key)) { $seen[$key] = $true; [void]$out.Add($p) }
  }
  $NameCache[$pl] = $out
  return ,$out
}

# (score, reason) of a roster name against a mod player; score < 0: different people.
function Name-Score($rp, [string]$pl, $rec) {
  $r = Parse-Name $rp.name
  if (-not $r.Key) { return @(-1, 'no name') }
  $bs = -1
  $br = 'surname differs'
  foreach ($mp in (Record-Names $pl $rec)) {
    if ($mp.Key -ceq $r.Key) { $s = 3 }
    elseif ($mp.Last -and ($mp.Last -ceq $r.Last)) { $s = 2 }
    else { continue }
    if ($r.Initial -and $mp.Initial) {
      if ($r.Initial -cne $mp.Initial) {
        if (($br -cne 'surname + initial') -and $s -gt $bs) { $bs = $s; $br = 'initial differs' }
        continue
      }
      $s += 2
    }
    if ($r.Initial -and $mp.Initial) { $reason = 'surname + initial' } else { $reason = 'surname' }
    if (($s -gt $bs) -or (($s -eq $bs) -and ([string]::CompareOrdinal($reason, $br) -gt 0))) { $bs = $s; $br = $reason }
  }
  return @($bs, $br)
}

function Birth-Parts($text) {
  $m = [regex]::Match([string]$text, '^\s*(\d{4})[/-](\d{1,2})[/-](\d{1,2})')
  if (-not $m.Success) { return $null }
  return @([int]$m.Groups[1].Value, [int]$m.Groups[2].Value, [int]$m.Groups[3].Value)
}

function Latest-Block($rec) {
  $stats = V $rec 'stats'
  if (($null -eq $stats) -or ($stats.Count -eq 0)) { return (New-Dict) }
  $keys = Sorted-Keys $stats
  return $stats[$keys[$keys.Length - 1]]
}

function Score-Candidate($rp, [string]$pl, $rec) {
  $ns = Name-Score $rp $pl $rec
  $nameScore = $ns[0]
  $why = $ns[1]
  if ($nameScore -lt 2) { return $null }
  $born = Birth-Parts (V $rec 'birthdate')
  $block = Latest-Block $rec
  if ($why -ceq 'initial differs') {
    $year = $rp.birth[0] + $SeasonInt - 2006
    $ok = $born -and ([math]::Abs($born[0] - $year) -le 1) -and $rp.positions[0] -and ((S $block 'position1') -ceq $rp.positions[0])
    if (-not $ok) { return $null }
  }
  $score = $nameScore
  $year = $rp.birth[0]
  if ($born) {
    if ($born[0] -eq $year) {
      $score += 3
      $real = ($born[1] -ne 1) -or ($born[2] -ne 1)
      if ($real -and $born[1] -eq $rp.birth[1] -and $born[2] -eq $rp.birth[2]) { $score += 2 }
    } elseif ([math]::Abs($born[0] - $year) -eq 1) {
      $score += 1
    } else {
      $score -= 3
    }
  }
  $modPos = @()
  foreach ($k in 'position1', 'position2', 'position3') { $p = S $block $k; if ($p) { $modPos += $p } }
  if ($modPos.Count -gt 0 -and $rp.positions[0]) {
    if ((S $block 'position1') -ceq $rp.positions[0]) { $score += 1 }
    elseif (@($rp.positions | Where-Object { $_ -and ($modPos -ccontains $_) }).Count -gt 0) { }
    else { $score -= 1 }
  }
  if ($rp.nationalities.Count -gt 0 -and ($rp.nationalities -ccontains (S $block 'nationality'))) { $score += 1 }
  $h = 0
  if ([int]::TryParse((S $block 'height'), [ref]$h) -and $rp.height -and [math]::Abs($h - $rp.height) -le 3) { $score += 1 }
  return $score
}

# ---------------------------------------------------------------- the roster file
$Latin1 = [Text.Encoding]::GetEncoding(28591)
$POSITIONS = @{ 1 = 'loosehead_prop'; 2 = 'hooker'; 3 = 'tighthead_prop'; 4 = 'second_row'; 5 = 'blindside_flanker'; 6 = 'openside_flanker'; 7 = 'number_eight'; 8 = 'scrum_half'; 9 = 'fly_half'; 10 = 'winger'; 11 = 'centre'; 12 = 'fullback' }
$RATINGS1 = 'attack', 'defense', 'speed', 'acceleration', 'agility', 'handling', 'passing', 'kicking', 'kicking_power', 'goal_kicking', 'tackling', 'strength', 'rucking', 'scrummaging', 'hooking', 'lineout', 'discipline', 'aggression'
$RATINGS2 = 'stamina', 'consitance', 'temperament', 'creativity', 'bravery', 'fitness', 'crashball', 'gap_defense'
$SKILLS1 = 'command', 'passer', 'play_maker', 'scoring', 'goal_kicker', 'tactical_kicking', 'crashball', 'tackle_breaker'
$SKILLS2 = 'tackling', 'ball_winner', 'defensive_organisation', 'scrummager', 'jumper'
$NATIONS = @(
  @('Argentina', 0, 1), @('Australia', 0, 2), @('Canada', 0, 4), @('England', 0, 16), @('Fiji', 0, 32), @('France', 0, 64), @('Georgia', 0, 128),
  @('Ireland', 1, 1), @('Italy', 1, 2), @('Japan', 1, 4), @('Namibia', 1, 8), @('New Zealand', 1, 16), @('Romania', 1, 32), @('Russia', 1, 64), @('Samoa', 1, 128),
  @('Scotland', 2, 1), @('South Africa', 2, 2), @('Tonga', 2, 8), @('Pacific Islands', 2, 16), @('Uruguay', 2, 32), @('USA', 2, 64), @('Wales', 2, 128))
$SKIN_TONES = 'light', 'l_medium', 'd_medium', 'dark'
$TAPES = 'none', 'left', 'right', 'both'
$SET_PLAYS = 'classic', 'pivot', 'pocket', 'dummy_switch', 'miss', 'cross_kick', 'loop', 'miss_pivot'
$ROLE_KEYS = 'captain', 'viceCaptain', 'longGK', 'shortGK', 'longPunt', 'shortPunt', 'kickoff'
$PLAYER_COUNT = 2001; $PLAYER_SIZE = 0x64; $TEAM_COUNT = 142; $TEAM_SIZE = 0x68

function Read-Roster([string]$path) {
  $data = [IO.File]::ReadAllBytes($path)
  if ($data.Length -ge 6 -and $Latin1.GetString($data, 0, 6) -ceq '20CMTX') {
    $teamsAt = 0x80; $playersAt = 0x3A30 + 4
  } else {
    $teamsAt = 0x30DA8; $playersAt = 4
  }
  if ($data.Length -lt $playersAt + $PLAYER_COUNT * $PLAYER_SIZE -or $data.Length -lt $teamsAt + $TEAM_COUNT * $TEAM_SIZE) {
    throw "$path is too small to be a Rugby 08 roster."
  }
  $players = New-Object 'System.Collections.Generic.Dictionary[int,object]'
  for ($i = 0; $i -lt $PLAYER_COUNT; $i++) {
    $o = $playersAt + $i * $PLAYER_SIZE
    $rid = [int][BitConverter]::ToUInt16($data, $o)
    $nameBytes = New-Object 'System.Collections.Generic.List[byte]'
    for ($k = 0x04; $k -lt 0x12; $k++) { if ($data[$o + $k] -eq 0) { break }; $nameBytes.Add($data[$o + $k]) }
    $name = $Latin1.GetString($nameBytes.ToArray()).Trim()
    if ($rid -eq 0 -or -not $name) { continue }
    $b14 = $data[$o + 0x14]
    $s1 = $data[$o + 0x54]; $s2 = $data[$o + 0x55]
    $nat = New-List
    foreach ($n in $NATIONS) { if ($data[$o + 0x18 + $n[1]] -band $n[2]) { [void]$nat.Add($n[0]) } }
    $ratings = New-Dict
    for ($k = 0; $k -lt $RATINGS1.Count; $k++) { $ratings[$RATINGS1[$k]] = [int]$data[$o + 0x21 + $k] }
    for ($k = 0; $k -lt $RATINGS2.Count; $k++) { $ratings[$RATINGS2[$k]] = [int]$data[$o + 0x36 + $k] }
    $skills = New-List
    for ($k = 0; $k -lt $SKILLS1.Count; $k++) { if ($s1 -band (1 -shl $k)) { [void]$skills.Add($SKILLS1[$k]) } }
    for ($k = 0; $k -lt $SKILLS2.Count; $k++) { if ($s2 -band (1 -shl $k)) { [void]$skills.Add($SKILLS2[$k]) } }
    $pos = @('', '', '')
    $lo = [int]($b14 -band 0x0F); $hi = [int]($b14 -shr 4); $p3 = [int]$data[$o + 0x15]
    if ($POSITIONS.ContainsKey($lo)) { $pos[0] = $POSITIONS[$lo] }
    if ($POSITIONS.ContainsKey($hi)) { $pos[1] = $POSITIONS[$hi] }
    if ($POSITIONS.ContainsKey($p3)) { $pos[2] = $POSITIONS[$p3] }
    $tend = [int]$data[$o + 0x20]; if ($tend -ge 11) { $tend = 0 }
    $ft = [int]($data[$o + 0x59] -band 0x18)
    $finger = 'none'
    if ($ft -eq 16) { $finger = 'left' } elseif ($ft -eq 8) { $finger = 'right' } elseif ($ft -eq 24) { $finger = 'both' }
    $foot = 'left_footed'
    if ($data[$o + 0x1F] -band 0x80) { $foot = 'right_footed' }
    $socks = 'down'
    if ($data[$o + 0x59] -band 0x04) { $socks = 'up' }
    $players[$rid] = [pscustomobject]@{
      rid = $rid
      name = $name
      commentary = [int][BitConverter]::ToUInt16($data, $o + 2)
      positions = $pos
      weight = [int][math]::Round(($data[$o + 0x16] + 100) * 0.453)
      nationalities = @($nat)
      height = [int][math]::Round(($data[$o + 0x1C] + 59.2126) * 2.54)
      birth = @((1900 + [int]$data[$o + 0x1D]), [int]$data[$o + 0x1E], [int]($data[$o + 0x1F] -band 0x7F))
      foot = $foot
      tendency = $tend
      ratings = $ratings
      skills = @($skills)
      boot = [int]($data[$o + 0x58] -band 0x0F)
      finger = $finger
      socks = $socks
      face = [int][BitConverter]::ToUInt16($data, $o + 0x5A)
      skin = $SKIN_TONES[[int]($data[$o + 0x5D] -band 3)]
      wrist = $TAPES[[int](($data[$o + 0x5D] -shr 5) -band 3)]
      gloves = [bool]($data[$o + 0x5E] -band 0x08)
      thigh = $TAPES[[int]($data[$o + 0x5E] -band 3)]
    }
  }
  # team names: the roster has none, the stock teams.csv does (id,yes,kind,name)
  $names = @{}
  foreach ($line in [IO.File]::ReadAllLines($TeamsCsv, $Latin1)) {
    $c = $line.Split(',')
    if ($c.Count -ge 4 -and $c[0].Trim() -match '^\d+$') { $names[[int]$c[0].Trim()] = @($c[2].Trim(), $c[3].Trim()) }
  }
  $teams = New-Object 'System.Collections.Generic.List[object]'
  for ($i = 0; $i -lt $TEAM_COUNT; $i++) {
    $o = $teamsAt + $i * $TEAM_SIZE
    $squad = New-List
    for ($k = 0; $k -lt 30; $k++) {
      $v = [int][BitConverter]::ToUInt16($data, $o + 4 + 2 * $k)
      if ($v -ne 0) { [void]$squad.Add($v) }
    }
    if ($squad.Count -eq 0) { continue }
    $roles = New-Dict
    for ($k = 0; $k -lt 7; $k++) { $roles[$ROLE_KEYS[$k]] = [int][BitConverter]::ToUInt16($data, $o + 0x44 + 2 * $k) }
    $sp = New-Dict
    $spKeys = 'up', 'down', 'left', 'right'
    for ($k = 0; $k -lt 4; $k++) {
      $v = [int]$data[$o + 0x60 + $k]
      if ($v -lt $SET_PLAYS.Count) { $sp[$spKeys[$k]] = $SET_PLAYS[$v] } else { $sp[$spKeys[$k]] = '' }
    }
    $kind = ''; $tname = "Team $($i + 1)"
    if ($names.ContainsKey($i + 1)) { $kind = $names[$i + 1][0]; $tname = $names[$i + 1][1] }
    [void]$teams.Add([pscustomobject]@{ id = $i + 1; name = $tname; kind = $kind; squad = @($squad); roles = $roles; setPlays = $sp })
  }
  if ($players.Count -eq 0) { throw "$path : no players found, not a Rugby 08 roster?" }
  return [pscustomobject]@{ players = $players; teams = $teams }
}

# ---------------------------------------------------------------- the mod's data (pack + your edits)
function Load-Mod {
  $m = [pscustomobject]@{
    Players = New-Dict          # pid -> effective record
    PlayerHome = @{}            # pid -> 'players/players.json'
    PlayerBase = @{}            # pid -> pack record (none for ids a user created)
    FileCount = @{}             # home -> players defined
    Teams = New-Dict            # tid -> effective {season: block}
    TeamHome = @{}              # tid -> 'teams/Folder/folder.json'
    TeamBase = @{}              # tid -> pack record
    TeamIds = @{}               # every team id of every json under teams\
    TeamDirs = @{}              # lower-case folder names
    Edits = @{ players = @{}; teams = @{} }
  }
  $pdir = Join-Path $ModDir 'players'
  foreach ($f in (Get-ChildItem -Path $pdir -Filter *.json -File | Sort-Object Name)) {
    Write-Host "  reading $($f.Name)"
    $data = Read-Json $f.FullName
    if ($data -isnot [System.Collections.IDictionary]) { continue }
    $homeRel = 'players/' + $f.Name
    foreach ($k in @($data.Keys)) {
      $m.Players[[string]$k] = $data[$k]
      $m.PlayerHome[[string]$k] = $homeRel
      $m.PlayerBase[[string]$k] = $data[$k]
    }
  }
  $tdir = Join-Path $ModDir 'teams'
  foreach ($d in (Get-ChildItem -Path $tdir -Directory | Sort-Object Name)) {
    $m.TeamDirs[$d.Name.ToLowerInvariant()] = $true
    foreach ($f in (Get-ChildItem -Path $d.FullName -Filter *.json -File | Sort-Object Name)) {
      try { $data = Read-Json $f.FullName } catch { continue }
      if ($data -isnot [System.Collections.IDictionary]) { continue }
      foreach ($k in @($data.Keys)) { $m.TeamIds[[string]$k] = $true }
      if ($f.Name -ceq (($d.Name.ToLowerInvariant().Replace(' ', '_')) + '.json')) {
        foreach ($k in @($data.Keys)) {
          $m.Teams[[string]$k] = $data[$k]
          $m.TeamHome[[string]$k] = 'teams/' + $d.Name + '/' + $f.Name
          $m.TeamBase[[string]$k] = $data[$k]
        }
      }
    }
  }
  # your existing edits lie over the pack
  foreach ($kind in 'players', 'teams') {
    $dir = Join-Path $EditsDir $kind
    if (-not (Test-Path $dir)) { continue }
    foreach ($f in (Get-ChildItem -Path $dir -Filter *.json -File | Sort-Object Name)) {
      $edit = Read-Json $f.FullName
      if ($edit -isnot [System.Collections.IDictionary] -or -not (Has $edit 'mine')) { continue }
      $id = [string]$edit['id']
      $m.Edits[$kind][$id] = $edit
      if ($kind -eq 'players') {
        if ($null -eq $edit['mine']) { [void]$m.Players.Remove($id) } else { $m.Players[$id] = $edit['mine'] }
        $m.PlayerHome[$id] = [string]$edit['home']
      } else {
        if ($null -eq $edit['mine']) { [void]$m.Teams.Remove($id) } else { $m.Teams[$id] = $edit['mine'] }
        $m.TeamHome[$id] = [string]$edit['home']
        $m.TeamIds[$id] = $true
      }
    }
  }
  foreach ($pl in @($m.Players.Keys)) {
    $h = $m.PlayerHome[$pl]
    if ($m.FileCount.ContainsKey($h)) { $m.FileCount[$h]++ } else { $m.FileCount[$h] = 1 }
  }
  return $m
}

# ids of records you create come from this install's own block (user_data\edits\ids.json)
function Get-IdStart {
  $path = Join-Path $EditsDir 'ids.json'
  if (Test-Path $path) {
    try { return [int64]((Read-Json $path)['start']) } catch { }
  }
  $start = 10000000 + (Get-Random -Minimum 0 -Maximum 19900) * 100000
  if (-not $DryRun) {
    $d = New-Dict; $d['start'] = $start
    Write-Json $path $d
  }
  return [int64]$start
}
function Next-Id([int64]$start, $used) {
  $max = $start - 1
  foreach ($u in $used) {
    $n = 0L
    if ([int64]::TryParse([string]$u, [ref]$n) -and $n -ge $start -and $n -lt $start + 100000 -and $n -gt $max) { $max = $n }
  }
  return $max + 1
}

# ---------------------------------------------------------------- building records
$ATTRS = 'attack', 'defense', 'speed', 'acceleration', 'agility', 'handling', 'passing', 'kicking', 'kicking_power', 'goal_kicking', 'tackling', 'strength', 'rucking', 'scrummaging', 'hooking', 'lineout', 'discipline', 'aggression', 'stamina', 'consitance', 'temperament', 'creativity', 'bravery', 'fitness'
$APPEARANCE = 'position1', 'position2', 'position3', 'nationality', 'height', 'weight', 'skin_tone', 'skin', 'skin_overlay', 'face', 'foot', 'headgear', 'boot_style', 'socks', 'gloves', 'wrist_tape', 'tight_tape', 'finger_tape'
$SS = @{}   # file skill -> ss_ key suffix (same names)

function New-PlayerSeason {
  $b = New-Dict
  foreach ($k in $ATTRS) { $b[$k] = '50' }
  foreach ($k in $APPEARANCE) { $b[$k] = '' }
  $b['position1'] = 'centre'; $b['skin_tone'] = 'light'; $b['foot'] = 'right_footed'
  $b['socks'] = 'down'; $b['boot_style'] = '0'; $b['skin_overlay'] = (New-List)
  $b['height'] = '180'; $b['weight'] = '70'
  foreach ($k in 'wrist_tape', 'tight_tape', 'finger_tape') { $b[$k] = 'none' }
  return $b
}

$StockFaces = @{}
if (Test-Path $FacesJson) { foreach ($f in (Read-Json $FacesJson)) { $StockFaces[[int]$f['id']] = $true } }

# The season block fields the roster gives (every group of the wizard on).
function Set-SeasonFields($rp, $block, [bool]$isNew) {
  # positions
  if ($rp.positions[0] -or -not (S $block 'position1')) {
    for ($i = 0; $i -lt 3; $i++) { $block["position$($i + 1)"] = [string]$rp.positions[$i] }
    if (-not $rp.positions[0]) { $block['position1'] = 'centre' }
  }
  # physical
  $h = $rp.height
  if ($h -lt 151) { $h = 151 }
  $block['height'] = [string]$h
  $block['weight'] = [string]$rp.weight
  $block['foot'] = [string]$rp.foot
  # ratings, extras
  foreach ($k in $ATTRS) { if ($rp.ratings.ContainsKey($k)) { $block[$k] = [string][math]::Min(99, $rp.ratings[$k]) } }
  foreach ($k in 'crashball', 'gap_defense') { $block[$k] = [string][math]::Min(99, $rp.ratings[$k]) }
  $block['special_ability'] = [string]$rp.tendency
  foreach ($k in ($SKILLS1 + $SKILLS2)) {
    if ($rp.skills -ccontains $k) { $block["ss_$k"] = 'yes' } else { $block["ss_$k"] = '' }
  }
  # appearance (a custom skin image or glove image is the mod's own artwork: kept)
  $skinImage = (S $block 'skin') -match '(?i)\.(png|bmp|jpg|jpeg)$'
  if (-not $skinImage) { $block['skin_tone'] = [string]$rp.skin }
  $block['wrist_tape'] = [string]$rp.wrist
  $block['tight_tape'] = [string]$rp.thigh
  $block['finger_tape'] = [string]$rp.finger
  $block['socks'] = [string]$rp.socks
  $block['boot_style'] = [string]$rp.boot
  $g = S $block 'gloves'
  if (-not ($g -and $g -ne 'yes')) { if ($rp.gloves) { $block['gloves'] = 'yes' } else { $block['gloves'] = '' } }
  # nationality: the first one listed
  if ($rp.nationalities.Count -gt 0) { $block['nationality'] = [string]$rp.nationalities[0] }
  # head: the stock face number, unless the player has a head file of the mod's own
  $face = S $block 'face'
  $custom = $face -and ($face -notmatch '^\d+$')
  if ($StockFaces.ContainsKey($rp.face) -and -not $custom) { $block['face'] = [string]$rp.face }
}

function New-Birthdate($rp) {
  $y = $rp.birth[0]; $mo = $rp.birth[1]; $d = $rp.birth[2]
  if ($mo -eq 0) { $mo = 1 }
  if ($d -eq 0) { $d = 1 }
  $ok = ($y -gt 0) -and ($mo -ge 1 -and $mo -le 12) -and ($d -ge 1) -and ($d -le [DateTime]::DaysInMonth($y, [math]::Min($mo, 12)))
  if (-not $ok) { $mo = 1; $d = 1 }
  return ('{0:0000}/{1:00}/{2:00}' -f $y, $mo, $d)
}

function New-PlayerRecord($rp) {
  $parsed = Parse-Name $rp.name
  $r = New-Dict
  $r['display_name'] = [string]$rp.name; $r['first_name'] = ''; $r['last_name'] = ''
  $r['birthdate'] = ''; $r['commentary'] = ''; $r['stats'] = (New-Dict)
  $r['display_name'] = Game-Name $parsed.Initial (Display-Surname $parsed) $parsed.Star
  $r['birthdate'] = New-Birthdate $rp
  if ($rp.commentary) { $r['commentary'] = [string]$rp.commentary }
  $r['last_name'] = Display-Surname $parsed
  if ($parsed.Given.Count -gt 0 -and $parsed.Given[0].Length -gt 1) { $r['first_name'] = $parsed.Given[0] }
  $block = New-PlayerSeason
  Set-SeasonFields $rp $block $true
  $r['stats'][$Season] = $block
  return $r
}

# the mod player gets the season; its name, birth date and commentary stay
function Update-PlayerRecord($rp, $rec) {
  $rec = Copy-Obj $rec
  if ($null -eq $rec['stats']) { $rec['stats'] = (New-Dict) }
  $stats = $rec['stats']
  if (-not $stats.ContainsKey($Season)) {
    if ($stats.Count -gt 0) {
      $best = $null; $bd = 100000
      foreach ($k in @($stats.Keys)) {
        $d = 999
        if ($k -match '^\d+$') { $d = [math]::Abs([int]$k - $SeasonInt) }
        if ($d -lt $bd) { $bd = $d; $best = $k }
      }
      $stats[$Season] = Copy-Obj $stats[$best]
    } else {
      $stats[$Season] = New-PlayerSeason
    }
  }
  Set-SeasonFields $rp $stats[$Season] $false
  $sorted = New-Dict
  foreach ($k in (Sorted-Keys $stats)) { $sorted[$k] = $stats[$k] }
  $rec['stats'] = $sorted
  return $rec
}

# ---------------------------------------------------------------- the plan
$CATEGORY = @{
  'international' = @('international', 'international'); 'allstars' = @('special', 'representatives')
  'college' = @('club', 'representatives'); 'england' = @('club', 'england'); 'france' = @('club', 'france')
  'ireland' = @('club', 'other_european'); 'italy' = @('club', 'other_european')
  'scotland' = @('club', 'other_european'); 'wales' = @('club', 'other_european')
  'australia' = @('club', 'southern_hemisphere'); 'new zealand' = @('club', 'southern_hemisphere')
  'south africa' = @('club', 'southern_hemisphere')
}
$SKIPPED = @{ 'backup' = $true; 'user' = $true }

Write-Host "Roster: $Roster"
$ros = Read-Roster $Roster
Write-Host ("  {0} players, {1} teams with a squad" -f $ros.players.Count, $ros.teams.Count)
Write-Host 'Reading the mod data (the player file is big, this takes a moment)...'
$mod = Load-Mod
Write-Host ("  {0} players, {1} teams" -f $mod.Players.Count, $mod.Teams.Count)

# name index: last word of the surname -> player ids
$Index = @{}
foreach ($pl in @($mod.Players.Keys)) {
  foreach ($p in (Record-Names $pl $mod.Players[$pl])) {
    if (-not $p.Last) { continue }
    if (-not $Index.ContainsKey($p.Last)) { $Index[$p.Last] = New-List }
    $l = $Index[$p.Last]
    if ($l.Count -eq 0 -or $l[$l.Count - 1] -cne $pl) { [void]$l.Add($pl) }
  }
}

# the teams to import, and the mod team each one goes into
function Norm-Name([string]$n) { return (Fold $n.Replace('^', '')) }
$teamByName = @{}
foreach ($tid in @($mod.Teams.Keys)) {
  foreach ($sk in @($mod.Teams[$tid].Keys)) {
    $info = $mod.Teams[$tid][$sk]
    if ($info -is [System.Collections.IDictionary]) {
      $key = Norm-Name (S $info 'name')
      if ($key -and -not $teamByName.ContainsKey($key)) { $teamByName[$key] = $tid }
    }
  }
}
$plan = New-List
foreach ($t in $ros.teams) {
  if ($SKIPPED.ContainsKey($t.kind)) { continue }
  $cat = @('club', 'other_european')
  if ($CATEGORY.ContainsKey($t.kind)) { $cat = $CATEGORY[$t.kind] }
  $link = 'new'
  $key = Norm-Name $t.name
  if ($key -and $teamByName.ContainsKey($key)) { $link = $teamByName[$key] }
  [void]$plan.Add([pscustomobject]@{ team = $t; type = $cat[0]; group = $cat[1]; link = $link })
}

# the players of those squads (the first 22 of each), matched
$scope = New-List
$seenRid = @{}
foreach ($c in $plan) {
  $n = 0
  foreach ($rid in $c.team.squad) {
    if ($n -ge 22) { break }
    $n++
    if ($ros.players.ContainsKey($rid) -and -not $seenRid.ContainsKey($rid)) { $seenRid[$rid] = $true; [void]$scope.Add($rid) }
  }
}
Write-Host ("Matching {0} players..." -f $scope.Count)
$match = @{}          # rid -> pid or $null (new)
$updates = @{}        # pid -> rid (first one wins)
$done = 0
foreach ($rid in $scope) {
  $rp = $ros.players[$rid]
  $parsed = Parse-Name $rp.name
  $best = $null; $bestScore = -1; $second = -1000
  if ($Index.ContainsKey($parsed.Last)) {
    $ranked = New-List
    foreach ($pl in $Index[$parsed.Last]) {
      $s = Score-Candidate $rp $pl $mod.Players[$pl]
      if ($null -ne $s -and $s -ge 0) { [void]$ranked.Add([pscustomobject]@{ pid = $pl; score = $s; idx = $ranked.Count }) }
    }
    if ($ranked.Count -gt 0) {
      $sorted = @($ranked | Sort-Object @{ Expression = 'score'; Descending = $true }, @{ Expression = 'idx'; Descending = $false })
      $best = $sorted[0].pid
    }
  }
  $match[$rid] = $best
  $done++
  if ($done % 200 -eq 0) { Write-Host "  $done / $($scope.Count)" }
}
$decision = @{}       # rid -> 'update' | 'create' | 'skip'
foreach ($rid in $scope) {
  $pl = $match[$rid]
  if ($null -eq $pl) { $decision[$rid] = 'create' }
  elseif ($updates.ContainsKey($pl)) { $decision[$rid] = 'skip' }     # two file players, one mod player: the first wins
  else { $updates[$pl] = $rid; $decision[$rid] = 'update' }
}
$nUpdate = @($scope | Where-Object { $decision[$_] -eq 'update' }).Count
$nCreate = @($scope | Where-Object { $decision[$_] -eq 'create' }).Count
$nSkip = @($scope | Where-Object { $decision[$_] -eq 'skip' }).Count
$nTeamNew = @($plan | Where-Object { $_.link -eq 'new' }).Count
Write-Host ''
Write-Host ("Season {0}: {1} players updated, {2} created, {3} skipped; {4} teams updated, {5} created" -f $Season, $nUpdate, $nCreate, $nSkip, ($plan.Count - $nTeamNew), $nTeamNew)
if ($DryRun) { Write-Host 'Dry run: nothing written.'; return }
if (-not $Yes) {
  $a = Read-Host 'Write these as your edits? [y/N]'
  if ($a -notmatch '^(y|yes)$') { Write-Host 'Cancelled.'; return }
}

# ---------------------------------------------------------------- write
$dataVersion = 'unknown'
$vf = Join-Path $ModDir 'VERSION'
if (Test-Path $vf) {
  foreach ($line in [IO.File]::ReadAllLines($vf)) { if ($line -match '^data_version=(.+)$') { $dataVersion = $Matches[1].Trim() } }
}
$now = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
function Edit-Name([string]$id) { return (($id.ToCharArray() | ForEach-Object { if ([char]::IsLetterOrDigit($_) -or $_ -eq '-' -or $_ -eq '_' -or $_ -eq '.') { $_ } else { '_' } }) -join '') + '.json' }
function Save-Edit([string]$kind, [string]$id, [string]$homeRel, $base, $record) {
  $old = $mod.Edits[$kind][$id]
  if ($null -ne $old) { $base = $old['base']; $homeRel = [string]$old['home'] }
  $edit = New-Dict
  $edit['format'] = 1; $edit['kind'] = $kind; $edit['id'] = $id; $edit['home'] = $homeRel
  $edit['base'] = $base; $edit['mine'] = $record
  $edit['data_version'] = $dataVersion; $edit['saved'] = $now
  Write-Json (Join-Path (Join-Path $EditsDir $kind) (Edit-Name $id)) $edit
}

$idStart = Get-IdStart
$homeNew = ($mod.FileCount.GetEnumerator() | Sort-Object Value -Descending | Select-Object -First 1).Key
if (-not $homeNew) { $homeNew = 'players/players.json' }
$usedPlayerIds = New-List
foreach ($k in $mod.Players.Keys) { [void]$usedPlayerIds.Add($k) }
$nextPlayer = Next-Id $idStart $usedPlayerIds

$pidFor = @{}
$created = 0; $updated = 0
Write-Host 'Writing players...'
foreach ($rid in $scope) {
  $rp = $ros.players[$rid]
  $d = $decision[$rid]
  if ($d -eq 'skip') { $pidFor[$rid] = $match[$rid]; continue }
  if ($d -eq 'update') {
    $pl = $match[$rid]
    $rec = Update-PlayerRecord $rp $mod.Players[$pl]
    Save-Edit 'players' $pl $mod.PlayerHome[$pl] $mod.PlayerBase[$pl] $rec
    $mod.Players[$pl] = $rec
    $pidFor[$rid] = $pl
    $updated++
  } else {
    $pl = [string]$nextPlayer
    $nextPlayer++
    $rec = New-PlayerRecord $rp
    Save-Edit 'players' $pl $homeNew $null $rec
    $mod.Players[$pl] = $rec
    $pidFor[$rid] = $pl
    $created++
  }
}

# teams
function Season-Stats($pl, [string]$season) {
  $rec = $mod.Players[$pl]
  $stats = V $rec 'stats'
  if (($null -eq $stats) -or ($stats.Count -eq 0)) { return (New-Dict) }
  if ($stats.ContainsKey($season)) { return $stats[$season] }
  $best = $null; $bd = 100000
  foreach ($k in @($stats.Keys)) {
    $x = 999
    if ($k -match '^\d+$') { $x = [math]::Abs([int]$k - [int]$season) }
    if ($x -lt $bd) { $bd = $x; $best = $k }
  }
  return $stats[$best]
}
$ROLE_RATING = @{ longGK = 'goal_kicking'; shortGK = 'goal_kicking'; longPunt = 'kicking_power'; shortPunt = 'kicking'; kickoff = 'kicking_power' }

$teamDirsUsed = $mod.TeamDirs
$tIds = New-List
foreach ($k in $mod.TeamIds.Keys) { [void]$tIds.Add($k) }
$nextTeam = Next-Id $idStart $tIds
$tCreated = 0; $tUpdated = 0
$warnings = New-List
Write-Host 'Writing teams...'
foreach ($c in $plan) {
  $t = $c.team
  # squad, roles and set plays in the mod's ids
  $squad = New-List
  foreach ($rid in $t.squad) {
    $pl = $pidFor[$rid]
    if ($pl -and -not $squad.Contains($pl)) { [void]$squad.Add($pl) }
    if ($squad.Count -ge 22) { break }
  }
  $starters = @($squad | Select-Object -First 15)
  $roles = New-Dict
  foreach ($key in $ROLE_KEYS) {
    $pl = $pidFor[$t.roles[$key]]
    if ($pl -and ($starters -contains $pl)) { $roles[$key] = $pl } else { $roles[$key] = '' }
  }
  foreach ($key in $ROLE_KEYS) {
    if ($roles[$key] -or $starters.Count -eq 0) { continue }
    if ($ROLE_RATING.ContainsKey($key)) {
      $rk = $ROLE_RATING[$key]; $bestPid = $starters[0]; $bestV = -1
      foreach ($sp in $starters) {
        $n = 0
        [void][int]::TryParse((S (Season-Stats $sp $Season) $rk), [ref]$n)
        if ($n -gt $bestV) { $bestV = $n; $bestPid = $sp }
      }
      $roles[$key] = $bestPid
    } elseif ($starters.Count -gt 9) { $roles[$key] = $starters[9] } else { $roles[$key] = $starters[0] }
  }
  $setPlays = New-Dict
  foreach ($k in 'up', 'down', 'left', 'right') { $setPlays[$k] = [string]$t.setPlays[$k] }
  if ($squad.Count -lt 22) { [void]$warnings.Add("$($t.name): $($squad.Count) players after skips, the game needs 22") }

  if ($c.link -eq 'new') {
    $info = New-Dict
    $info['name'] = [string]$t.name; $info['type'] = [string]$c.type; $info['ball'] = ''; $info['banners'] = ''
    $logos = New-Dict
    foreach ($k in 'main', 'frontend', 'small', 'left', 'right') { $logos[$k] = '' }
    $info['logos'] = $logos
    $kits = New-Dict
    foreach ($kn in 'home', 'away') {
      $kit = New-Dict
      foreach ($k in 'frontKitFile', 'backKitFile', 'previewFile', 'color') { $kit[$k] = '' }
      $kits[$kn] = $kit
    }
    $info['kits'] = $kits
    $info['roles'] = $roles; $info['setPlays'] = $setPlays; $info['players'] = $squad
    $info['group'] = [string]$c.group
    $seasons = New-Dict
    $seasons[$Season] = $info
    # a folder for it, named so that no other folder or <folder>.json collides
    $base = (($t.name -replace '[^A-Za-z0-9 _-]', '') -replace '\s+', ' ').Trim()
    if (-not $base) { $base = "Team $($t.id)" }
    $folder = $base; $n = 1
    $stems = @{}
    foreach ($dn in @($teamDirsUsed.Keys)) { $stems[$dn.Replace(' ', '_')] = $true }
    while ($teamDirsUsed.ContainsKey($folder.ToLowerInvariant()) -or $stems.ContainsKey($folder.ToLowerInvariant().Replace(' ', '_'))) {
      $n++; $folder = "$base $n"
    }
    $teamDirsUsed[$folder.ToLowerInvariant()] = $true
    [void](New-Item -ItemType Directory -Path (Join-Path (Join-Path $ModDir 'teams') $folder) -Force)
    $tid = [string]$nextTeam
    $nextTeam++
    $homeRel = 'teams/' + $folder + '/' + $folder.ToLowerInvariant().Replace(' ', '_') + '.json'
    Save-Edit 'teams' $tid $homeRel $null $seasons
    $mod.Teams[$tid] = $seasons
    $mod.TeamHome[$tid] = $homeRel
    $tCreated++
  } else {
    $tid = [string]$c.link
    $seasons = Copy-Obj $mod.Teams[$tid]
    if (-not $seasons.ContainsKey($Season)) {
      $latest = $null
      foreach ($k in (Sorted-Keys $seasons)) {
        $s = $seasons[$k]
        if (($s -is [System.Collections.IDictionary]) -and ((V $s 'enabled') -ne $false) -and ((V $s 'draft') -ne $true)) { $latest = $k }
      }
      if ($null -ne $latest) { $seasons[$Season] = Copy-Obj $seasons[$latest] }
      else {
        $blank = New-Dict
        $blank['name'] = [string]$t.name; $blank['type'] = [string]$c.type; $blank['group'] = [string]$c.group
        $seasons[$Season] = $blank
      }
      $sorted = New-Dict
      foreach ($k in (Sorted-Keys $seasons)) { $sorted[$k] = $seasons[$k] }
      $seasons = $sorted
    }
    $info = $seasons[$Season]
    $info['name'] = [string]$t.name
    $info['players'] = $squad; $info['setPlays'] = $setPlays; $info['roles'] = $roles
    Save-Edit 'teams' $tid $mod.TeamHome[$tid] $mod.TeamBase[$tid] $seasons
    $mod.Teams[$tid] = $seasons
    $tUpdated++
  }
}

Write-Host ''
foreach ($w in $warnings) { Write-Host "  warning: $w" }
Write-Host ("Done: {0} players created, {1} updated, {2} teams created, {3} updated." -f $created, $updated, $tCreated, $tUpdated)
Write-Host "Saved as your edits ($EditsDir). Start the mod to use them; revert any record from Tools > My edits."
Write-Host 'New teams have no kits, logos or banners yet: add them in the team editor.'
