# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).

## [0.4.1] - 2026-12-03

### Fixed

- Harden phone lifecycle operations
- Treat a quiet session after reboot as unconfirmed

### Changed

- Update dnspython and opentelemetry-api
- Deduplicate file scanner
- Consolidate shared UI helpers
- Reduce FastAPI production dependencies
- Simplify phone configuration parsing
- Reduce NiceGUI page complexity
- Address stricter Ruff diagnostics

### Documentation

- Correct and complete function docstrings

## [0.4.0] - 2026-11-06

### Fixed

- Validate and normalize SIP secret mode
- Removed erroneous file

### Changed

- Resolve voicemail and caller ID paths from settings
- Centralize editor configuration and hide validation inputs
- Migrate runtime consumers to lazy settings
- Create the application through an explicit factory

### Documentation

- Explain lazy settings and factory-based startup

## [0.3.0] - 2026-11-05

### Added

- Make the call forwarding gateway a setting

### Fixed

- Name backups in the server's local timezone
- Correct prompt wording and leftover typos

## [0.2.1] - 2026-11-05

### Fixed

- Use lowercase users in call forwarding example
- Add call forwarding to the nav menu and pages package
- Remove debug logging and fix search prompt wording
- Strip caller ID matches and skip a missing sip.conf
- Support $EDITOR values with arguments
- Narrow backup error handling and clarify copy errors

### Documentation

- Fix typos and stale docstrings

## [0.2.0] - 2026-11-05

### Added

- Add function to check for required paths
- Add extension validation function
- Add function to ask user for extension
- Add extension searching
- Add function to search .xml files for ext
- Add MAC address read/validate functions
- Add menu to select function to run
- Add functionality to search for MAC address
- Report all missing files before raising
- Add optional argument
- Add bool return type to ext/mac searching
- Add python implementation of phone registration
- Add phone registration feature
- Add phone removal script
- Add script to check Asterisk process status and reload configuration modules
- Add script to select and edit configuration files interactively
- Add option to edit system files in menu
- Add search filtering to menu select
- Add Asterisk reload function to menu
- Add voicemail password reset option
- Add script to reboot phone via SSH
- Add replace phone workflow
- Add live call watcher
- Add FastAPI app and implement search functions
- Add caller id search functionality
- Implemented functions for searching caller IDs
- Add caller id editing
- Fix the rest of the scripts
- Add page for editing caller ID
- Add call forwarding to CLI
- Add call forwarding web page
- Optional shared login and network allowlist for web UI
- Add conventional branch enforcement
- Add atomic_write_text
- Lock config files during transactions

### Fixed

- Move MENU_OPTIONS back to main
- Normalize input and fix per-file warning bug
- Stop tracking asterisk config and scripts containing secrets
- Backup files to proper backup dir
- Restrict default hook execution to pre-commit stage
- Fix typo in prompt
- Switch from paramiko to pexpect
- Add shortcuts to files menu
- Fix .cnf.xml and voicemail
- Add voicemail config to sip.conf
- Fix typos and reduce python version
- Typo
- Allow caller ID matches to be unchecked
- Keep SIP secrets and voicemail PINs out of logs
- Validate config values at the service layer
- Ignore patch files
- Require phone SSH credentials instead of factory defaults
- Make files not executable
- Made the test actually test
- Report failure unless the reboot command was sent
- Keep old phone config until replacement succeeds
- Ruff format
- Keep edit caller ID results separate per user
- Normalize MAC addresses at every entry point
- Strip MAC whitespace after removing separators
- Match extensions exactly when searching and removing
- Write config files atomically
- Roll back config files byte-for-byte
- Convert low-level errors to project exceptions
- Keep the menu and web pages running after unexpected errors
- Reload Asterisk after web UI changes
- Refuse edits when the searched line has changed
- Create config backups with owner-only permissions
- Generate a random SIP secret for each phone

### Changed

- Move main.py to ./src
- Move extension search to own function
- Move extension searching to own file
- Move MAC addr search to its own file
- Move global vars, console, and log
- Rename globals.py to config.py
- Add type annotations
- Import Choice directly from questionary
- Dedupe match logging and tighten types
- Move prompts to new file
- Return list of matches instead of boolean
- Moved common functions to helpers file
- Refactor menu options to handle multiple functions
- Refactor REQUIRED_FILES to use tuple instead of dict
- Add error handling for user cancellation in prompt selection
- Add 'Exit' option to menu and handle it in main loop
- Switch filter search to shortcuts
- Move functions
- Reorganize into layered cli/core/services/schemas packages
- Rename src package to asterisk_phone_management and adopt src-layout imports
- Bring .gitignore in spec with GitHub's template
- Centralize search functions
- Various fixes
- Extract magic strings into centralized constants and fix typo
- Upgrade locked dependencies and pin ty and ruff
- Load call forwarding roster from config file
- Use Annotated path params and drop redundant response_model
- Add typed ask() wrapper for questionary prompts
- Make None and empty-value checks explicit for ty
- Certifi version bump
- Keep secret-named constants out of log messages

### Documentation

- Update module-level docstring
- Add README and AGPL-3.0 license
- State the extension-number PIN reset policy
