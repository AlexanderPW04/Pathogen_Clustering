# Independent cross-check of genomics/longitudinal.py in R (base stats + nlme; no project code).
#
# usage: Rscript validation/check_longitudinal_against_r.R <input.csv> <output.csv>
# The input has Location_Name, Days, Usable_Depth, Alt_Reads (one mutation).
# Williams' rho is found with uniroot (weighted Pearson X^2 = residual df) and the weighted binomial GLM
# with glm(); the mixed-effects growth curve uses nlme::lme with REML on the empirical logit.

args <- commandArgs(trailingOnly = TRUE)
d <- read.csv(args[1])
d$t <- d$Days / 30
d$site <- factor(d$Location_Name)
fit_weighted <- function(rho) {
  w <- 1 / (1 + (d$Usable_Depth - 1) * rho)
  suppressWarnings(glm(cbind(Alt_Reads, Usable_Depth - Alt_Reads) ~ 0 + site + t, family = binomial,
                       data = d, weights = w))
}
pearson <- function(fit, rho) {
  w <- 1 / (1 + (d$Usable_Depth - 1) * rho)
  p <- fitted(fit)
  sum(w * (d$Alt_Reads - d$Usable_Depth * p)^2 / (d$Usable_Depth * p * (1 - p)))
}
df_resid <- nrow(d) - (nlevels(d$site) + 1)
excess <- function(rho) pearson(fit_weighted(rho), rho) - df_resid
rho <- if (excess(0) <= 0) 0 else uniroot(excess, c(0, 0.999), tol = 1e-9)$root
g <- fit_weighted(rho)
scale <- max(1, pearson(g, rho) / df_resid)
se <- sqrt(vcov(g)["t", "t"] * scale)
library(nlme)
d$y <- log((d$Alt_Reads + 0.5) / (d$Usable_Depth - d$Alt_Reads + 0.5))
m <- lme(y ~ t, random = ~ t | site, data = d, method = "REML")
vc <- as.numeric(VarCorr(m)[, "StdDev"])
out <- data.frame(rho = rho, slope = unname(coef(g)["t"]), slope_se = se,
                  mixed_slope = unname(fixef(m)["t"]), mixed_slope_se = sqrt(vcov(m)["t", "t"]),
                  mixed_sd_intercept = vc[1], mixed_sd_slope = vc[2], mixed_residual_sd = vc[3])
write.csv(out, args[2], row.names = FALSE)
print(out)
