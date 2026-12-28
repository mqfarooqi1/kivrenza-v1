# Kivrenza Playground 1.0

Select **Changes** to run [a nested calculation](CHANGES.md). Click the Kivrenza mark to open the local guide.

[Profile retained rows and inspect diagnostic evidence](PROFILE.md).

[Validate by group or over time](VALIDATION.md).

[Train and evaluate a binary classifier](LEARN.md).

[Compare monthly forecasting models](FORECAST.md).

[Compare exposure groups and test sensitivity](INVESTIGATE.md).

[Set a probability requirement for a goal](RISK.md).

[Find a feasible target with achieve](GOALS.md).

[Change assumptions with simulate and compare the results](SIMULATE.md).

[Check input data with expect and quarantine](CONTRACTS.md).

[Formatting, input checks and shared syntax rules](TOOLING.md)

[Chart a grouped measure and inspect its evidence](CHARTS.md) in the Chart example.

[Explain a ranking and test first place](RANKING.md) in the Stability example.

[Connect two CSV files with a checked relationship](CONNECT.md) in the Connect example.

[Work with dates, text and missing values](VALUES.md) in the Tickets example.

[Build a table pipeline](PIPELINES.md) in the Sales example.

[Calculate and test each CSV row](ROWS.md) in the Rows example.

[Write functions and test decisions](FUNCTIONS.md) with the Functions example in the playground.

Run the bundled examples in your browser without a cloud account or a database.
Python 3.10+ is required on the computer hosting the local session.
There are no runtime dependencies outside the Python standard library.

## Launch

Extract the archive first. On Windows double-click **Start-Kivrenza.cmd**
if Python is available as python. Or open a terminal in the checkout and run

    python -m kivrenza_play

Use python3 on systems that provide it under that name. An installed wheel
also provides the kivrenza-play command. If the browser does not open, copy
the printed address. Use --no-browser to suppress automatic opening.
Stop the process with Ctrl+C. Closing the tab alone does not stop it.

## Try a question

| Example | Try this |
|---|---|
| Explore | Change the minimum to one and see channel enter the ranking. |
| Within | Raise the minimum to three and inspect missing coverage. |
| Ask | Compare three statistics and change the added value. |
| Case mix | Move the easy-delivery share from 50% to 25%. The simulated difference falls to -6.25 percentage points. |
| Challenge | Reduce the budget from five records to one. The claim now holds within the budget. |
| Worlds | Change expanded capacity to 135 and watch the inherited busy-day result. |
| Uncertainty | Increase the shared offset deviation. It cancels from the difference. |
| Mean | Change the inserted value from 40 to 41 to turn a tie into a reversal. |
| Median | Compare its four edits with the two needed for the mean. |
| 90th percentile | One extra long wait changes the conclusion. |

The slider is a visual exploration. Saving a report exports the original
calculation. Save .kvz exports the current program only. Keep its CSV
separately. Drafts and selected files stay per example until reset or
page reload. Ctrl+Enter runs, Ctrl+Space shows keyword and declared-name
suggestions, arrow keys select and Enter inserts. Use Command on macOS.
JSON shows exact values where available. Charts round display values.

## Data and boundaries

Use synthetic or approved data. Drop a UTF-8 CSV onto a CSV example.
Check column names and labels before running. Each run sends the program
and selected CSV to a Python process on 127.0.0.1. A program can read
the bundled inputs and the selected in-memory CSV. It cannot open
other files by naming a path. Matching uploads shadow bundled names until
removed. Removing a custom file leaves its use statement for editing.
Local draft storage is volatile. Downloaded reports may contain raw values.

This is a personal tool for trusted inputs. Do not expose the server to
a network. There is no remote login or hardened code sandbox. It runs
one subprocess per request with a 12-second timeout. Request reads also
have a 12-second idle limit. Limits are 24,000 source characters, a 2 MB CSV
and 4.5 MB of encoded request or report. The worker checks the encoded
report size before returning it.
Use the CLI for larger jobs. The playground uses one worker for worlds.
Raw byte hashes can differ after newline conversion or saving edits.

## Development checks

    python -m unittest -v
    node --check kivrenza_play/app.js

The browser assets and sample data are packaged with the interpreter.
Update gallery.json explicitly if a bundled example changes. The
playground tests compare each result with its corresponding source
example, excluding raw byte hashes that vary by checkout line endings.
