# Base R interface. Source the file before calling kivrenza_run().
kivrenza_run <- function(program, engine = "kivrenza.py",
                      python = Sys.getenv("KIVRENZA_PYTHON", "python"), data = NULL, .table = FALSE) {
  engine <- normalizePath(engine, mustWork = TRUE)
  program <- normalizePath(program, mustWork = TRUE)
  if (!is.null(data)) {
    if (!is.data.frame(data)) stop("data must be a data frame")
    folder <- tempfile("kivrenza ")
    if (!dir.create(folder)) stop("Cannot create temporary directory")
    on.exit(unlink(folder, recursive = TRUE), add = TRUE)
    lines <- readLines(program, encoding = "UTF-8", warn = FALSE)
    src <- paste(lines, collapse = "\n")
    pattern <- '^\\s*(use|from)\\s+"[^"\\n]+"'
    if (.table) {
      pattern <- '^\\s*(take)\\s+"[^"\\n]+"'
      if (anyDuplicated(names(data))) stop("Duplicate column names")
      if (!all(vapply(data, function(x) is.character(x) || (is.integer(x) && !is.object(x)), logical(1))))
        stop("Supply character or integer columns. Use decimal text for amounts")
    }
    if (!grepl(pattern, src, perl = TRUE)) stop("Expected an input statement at the start of the program")
    program <- file.path(folder, "input.kvz")
    writeLines(sub(pattern, '\\1 "data.csv"', src, perl = TRUE), program, useBytes = TRUE)
    write.csv(data, file.path(folder, "data.csv"), row.names = FALSE,
              na = "", fileEncoding = "UTF-8")
  }
  out <- tempfile()
  err <- tempfile()
  on.exit(unlink(c(out, err)), add = TRUE)
  status <- system2(python, c(shQuote(engine), shQuote(program), if (.table) "--table" else "--fields",
                              "--workers", "1"), stdout = out, stderr = err)
  if (status != 0) stop(paste(readLines(err, warn = FALSE), collapse = "\n"))
  fields <- read.csv(out, colClasses = "character", fileEncoding = "UTF-8",
                     na.strings = NULL, check.names = FALSE)
  if (.table) return(fields)
  setNames(fields$value, fields$path)
}

# Character columns preserve exact fractions, leading zeroes and literal NA.
kivrenza_table <- function(program, data = NULL, engine = "kivrenza.py",
                        python = Sys.getenv("KIVRENZA_PYTHON", "python")) {
  kivrenza_run(program, engine, python, data, .table = TRUE)
}
# Portable evidence: leave original program/CSV bytes intact.
# The CLI refuses to overwrite an existing destination.
kivrenza_evidence_export <- function(program, output, engine = "kivrenza.py",
                                    python = Sys.getenv("KIVRENZA_PYTHON", "python")) {
  engine <- normalizePath(engine, mustWork = TRUE)
  program <- normalizePath(program, mustWork = TRUE)
  output <- file.path(normalizePath(dirname(output), mustWork = TRUE), basename(output))
  err <- tempfile()
  out <- tempfile()
  on.exit(unlink(c(out, err)), add = TRUE)
  status <- system2(python, c(shQuote(engine), shQuote(program), "--portable-evidence",
                             shQuote(output)), stdout = out, stderr = err)
  if (status != 0) stop(paste(readLines(err, warn = FALSE), collapse = "\n"))
  invisible(output)
}

# Base R returns the versioned audit JSON as UTF-8 text without requiring
# jsonlite or converting rational values to binary floating point.
kivrenza_evidence_verify <- function(evidence, program = NULL, csv = NULL, inputs = NULL,
                                    root = NULL, sha256 = NULL, verifier = "kivrenza_audit.py",
                                    python = Sys.getenv("KIVRENZA_PYTHON", "python")) {
  verifier <- normalizePath(verifier, mustWork = TRUE)
  evidence <- normalizePath(evidence, mustWork = TRUE)
  args <- c(shQuote(verifier), shQuote(evidence), "--json")
  if (!is.null(program)) args <- c(args, "--program", shQuote(normalizePath(program, mustWork = TRUE)))
  if (!is.null(csv)) args <- c(args, "--csv", shQuote(normalizePath(csv, mustWork = TRUE)))
  if (!is.null(inputs)) {
    if (!is.character(inputs) || is.null(names(inputs)) || anyDuplicated(names(inputs)) ||
        any(!grepl("^[A-Za-z][A-Za-z0-9_-]{0,63}$", names(inputs))))
      stop("inputs must be a named character vector of logical IDs and paths")
    for (i in seq_along(inputs))
      args <- c(args, "--input", shQuote(paste0(names(inputs)[i], "=", normalizePath(inputs[i], mustWork = TRUE))))
  }
  if (!is.null(root)) args <- c(args, "--root", shQuote(root))
  if (!is.null(sha256)) args <- c(args, "--sha256", shQuote(sha256))
  err <- tempfile()
  out <- tempfile()
  on.exit(unlink(c(out, err)), add = TRUE)
  status <- system2(python, args, stdout = out, stderr = err)
  if (status != 0) stop(paste(readLines(err, warn = FALSE), collapse = "\n"))
  paste(readLines(out, encoding = "UTF-8", warn = FALSE), collapse = "\n")
}
