source("kivrenza.R")
r <- kivrenza_run("demo.kvz")
stopifnot(r[["/minimum"]] == "2", r[["/outcome"]] == "tie")
d <- read.csv("appointments.csv")
d$days[d$year == 2026] <- 15
stopifnot(kivrenza_run("demo.kvz", data = d)[["/minimum"]] == "1")
stopifnot(abs(as.numeric(kivrenza_run("uncertainty.kvz")[["/results/improved/value"]]) - 0.841344746) < 1e-8)
stopifnot(kivrenza_run("worlds.kvz")[["/worlds/busy_day/spare/mean"]] == "-5")
cat("Base R checks passed\n")
expected <- "f3eebb3cbe0576c6d6c6dd8a1764f4a5f63d892837b2a54fd227e6c1f422b462"
original <- read.csv("appointments.csv")
reversed <- original[rev(seq_len(nrow(original))), ]
stopifnot(r[["/evidence_sha256"]] == expected,
          kivrenza_run("demo.kvz", data = reversed)[["/evidence_sha256"]] == expected,
          kivrenza_run("demo.kvz", data = d)[["/evidence_sha256"]] != expected)
cat("Cross-runtime evidence checks passed\n")
challenge <- kivrenza_run("challenge.kvz")
stopifnot(challenge[["/minimum"]] == "2",
          challenge[["/edits/0/action"]] == "remove",
          challenge[["/edits/1/action"]] == "correct",
          challenge[["/current"]] == "20")
cat("Challenge passed\n")
effect <- kivrenza_run("effect.kvz")
stopifnot(effect[["/adjusted"]] == "1/8", effect[["/mix_distance"]] == "1/6")
cat("Standardisation passed\n")
q <- kivrenza_run("ask.kvz",data=read.csv("appointments.csv"))
stopifnot(q[["/answers/median/minimum"]] == "4")
cat("Ask passed\n")
w <- kivrenza_run("within.kvz", data=read.csv("clinics.csv"))
stopifnot(w[["/within/mean_change/mix"]] == "-12")
cat("Within passed\n")
e <- kivrenza_run("explore.kvz", data=read.csv("service.csv"))
stopifnot(e[["/explore/candidates/clinic/mean_change/mix"]] == "-12")
cat("Explore passed\n")
stopifnot(kivrenza_run("decisions.kvz")[["/results/gain/mean"]] == "25")
stopifnot(kivrenza_run("rows.kvz")[["/tables/3/counts/7/passed"]] == "3")
stopifnot(kivrenza_run("sales.kvz")[["/pipeline/rows/1/values/total"]] == "1250")
stopifnot(kivrenza_run("tickets.kvz")[["/pipeline/stages/3/filled"]] == "1")
stopifnot(kivrenza_run("orders.kvz")[["/pipeline/rows/1/values/total"]] == "180")
stopifnot(kivrenza_run("ranking.kvz")[["/pipeline/ranking/stability/counts/overtaken"]] == "2")
stopifnot(kivrenza_run("chart.kvz")[["/pipeline/chart/maximum"]] == "1250")
stopifnot(kivrenza_run("quality.kvz")[["/pipeline/contract/violations"]] == "7")
stopifnot(kivrenza_run("simulate.kvz")[["/pipeline/simulation/delta"]] == "641")
stopifnot(kivrenza_run("achieve.kvz")[["/pipeline/goal/total"]] == "5000")
stopifnot(abs(as.numeric(kivrenza_run("risk.kvz")[["/pipeline/goal/risk/chosen/success"]])-0.97257105)<1e-7)
stopifnot(kivrenza_run("investigate.kvz")[["/pipeline/investigation/adjusted"]] == "1/4")
stopifnot(kivrenza_run("forecast.kvz")[["/pipeline/forecast/model"]] == "annual trend")
stopifnot(kivrenza_run("learn.kvz")[["/pipeline/learning/selected"]] == "logistic")
stopifnot(kivrenza_run("later.kvz")[["/pipeline/learning/validation/blocks/test/first"]] == "2025-10")
stopifnot(kivrenza_run("profile.kvz")[["/pipeline/profile/duplicates/extra"]] == "1")
stopifnot(kivrenza_run("scale.kvz")[["/pipeline/rows/1/source_count"]] == "2")

input <- data.frame(account=c("001","NA","001","NA","1"),
                    amount=c("0.10","0.30","0.20",NA_character_,"-0.05"))
result <- kivrenza_table("exchange.kvz", input)
stopifnot(identical(result, kivrenza_table("exchange.kvz")),
          identical(result$account, c("001","NA","1")),
          identical(result$average, c("3/20","3/10","-1/20")),
          identical(result$source_count, c("2","1","1")))
cents <- c(10L,30L,20L,NA_integer_,-5L)
expected <- vapply(result$account, function(id)
    sum(cents[input$account == id], na.rm=TRUE), integer(1))
parts <- strsplit(result$total, "/", fixed=TRUE)
stopifnot(all(vapply(parts, function(x) as.integer(x[1])*100L, integer(1)) ==
              expected * vapply(parts, function(x) as.integer(x[2]), integer(1))))
stopifnot(nrow(kivrenza_table("exchange.kvz", input[FALSE,])) == 0)
cat("Exact table checks passed\n")
