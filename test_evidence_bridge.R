source("kivrenza.R")
folder <- tempfile("kivrenza evidence ")
stopifnot(dir.create(folder))
check <- function() {
  compare <- function(program, csv = NULL, verified = TRUE) {
    r_file <- file.path(folder, paste0(basename(program), ".r.json"))
    cli_file <- file.path(folder, paste0(basename(program), ".cli.json"))
    kivrenza_evidence_export(program,r_file)
    status <- system2(Sys.getenv("KIVRENZA_PYTHON","python"),
                      c(shQuote(normalizePath("kivrenza.py")),shQuote(normalizePath(program)),
                        "--portable-evidence",shQuote(cli_file)),stdout=TRUE,stderr=TRUE)
    stopifnot(is.null(attr(status,"status")))
    bytes <- function(path) readBin(path,"raw",n=as.integer(file.info(path)$size))
    stopifnot(identical(bytes(r_file),bytes(cli_file)))
    result <- kivrenza_evidence_verify(r_file,program=if (verified) program else NULL,csv=csv)
    stopifnot(grepl('"verified": true',result,fixed=TRUE),
              grepl(paste0('"program_verified": ',if (verified) "true" else "false"),result,fixed=TRUE))
    stopifnot(inherits(try(kivrenza_evidence_export(program,r_file),silent=TRUE),"try-error"))
    stopifnot(inherits(try(kivrenza_evidence_verify(r_file,program=if (verified) program else NULL,csv=csv,
                                                 sha256=paste(rep("0",64),collapse="")),silent=TRUE),"try-error"))
  }
  compare("ask.kvz","appointments.csv")
  compare("expression_history.kvz")
  compare("reversal.kvz","reversal.csv",FALSE)
  cat("Portable evidence R checks passed\n")
}
tryCatch(check(),finally=unlink(folder,recursive=TRUE))
