# Spec Delta

## MODIFIED Requirements

### Requirement: Settings declared in the manifest
The plugin manifest SHALL declare these settings with defaults and bounds: leadMinutes (2, 0-60), horizonMinutes (15, 1-240), pollMinutes (5, 1-60), toast (false), hidePast (false), scroll (Always | Never | A few times, default Always), scrollTimes (3, 1-20), mqttPort (1883, 1024-65535), mqttPrefix ("teams"), keepPresence (false).

#### Scenario: Fresh install
- **WHEN** the plugin is enabled without any configuration
- **THEN** it behaves with the defaults above

#### Scenario: Validation
- **WHEN** `omarchy plugin validate` runs on the repository
- **THEN** it reports the manifest as valid

#### Scenario: Keep presence is off by default
- **WHEN** the plugin is enabled without any configuration
- **THEN** it does not edit `idleDetection` in the Teams for Linux config and does not create an idle state file
