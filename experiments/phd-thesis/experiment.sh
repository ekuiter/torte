#!/bin/bash
# The following line uses curl to reproducibly install and run the specified revision of torte.
# Alternatively, torte can be installed manually (see https://github.com/ekuiter/torte).
# In that case, make sure to check out the correct revision manually and run ./torte.sh <this-file>.
TORTE_REVISION=main; [[ $TOOL != torte ]] && builtin source /dev/stdin <<<"$(curl -fsSL https://raw.githubusercontent.com/ekuiter/torte/$TORTE_REVISION/torte.sh)" "$@"

# This experiment implements my reproducible PhD thesis.
# It leverages the multipass architecture so that it can be entirely executed in one experiment.
# This provides code reuse, full automation, and notably also reuse of cloned systems and
# extracted feature models, which saves a ton of disk space/time and manually shuffling around data.
# At least 16GiB of RAM are recommended if no parameters are changed.
# On low-end machines, check the settings below to reduce parallelism and adjust the memory limit.

# each experiment pass corresponds to one chapter of the PhD thesis
# you can also adjust this to execute experiments only for a single chapter (no changes below needed)
# however, executing _more than one_ chapter generally only works if 3a-extraction is included as well
PASSES=(3a-extraction 3b-transformation \
    4a-configurability-linux 4b-configurability-other \
    5a-scalability-linux 5b-scalability-other \
    6-differences)

# these are all the systems we analyze (although not every pass analyzes every system)
# for reproducibility, we specify the latest release (for tags) and commit (for sampling) as of 2026-10-27
# for systems without tags, also include the latest extracted commit (needed by the transformation pass)
SYSTEMS_SPECS=(
    axtls,release-2.1.5,4bf767c8fdf907fb8d6ec7c877ac6a4023c2a35d
    barebox,v2026.10.0,26ba70a71b5303731699b5ac5be54ee3639641f8
    buildroot,2026.08,8fcca1794b352223f868daab062045860a827a45
    busybox,1_38_0,5eee8017a827659b6fb9e29ab1241eb4227c56f7
    coreboot,26.09,206078d6d990d0b7e51b5d87bc27349cb960ead0
    crosstool-ng,crosstool-ng-1.29.0,deacc28df92242014699eac9220e1d18fac3eeb6
    embtoolkit,embtoolkit-1.9.0,b9b2687bcb114f9b80381b9357aa3fe2d06e7d26
    entware,,36db8558ac7840d993cb11df1e47e0326d681077,a436d6db3be958dc50d00ecd5304d4d1b6fb9965
    freetz-ng,,7f9bc7ec79c2b01c53839d1f6c4bda21304caa15,bf8d35c9b2d625c282c1cead079ffc6839f69de5
    l4re,,50bbe8a981199e17865e8553a4eb02c387b339cf,627ff6f5d22d62e2602acc45b8b1e0c0f77a8f07
    linux,v7.3,e0d4c87f25acfef9071baf9d1cb08d65084e0baa
    nuttx,nuttx-13.1.0,a31c15492e1d093b251d7ec8ad096255c4042df3
    openadk,,7fe21d0a9b1a129e86f218454b56c753a81831b5,e503a84293b1585aad09aa6252dc4c0647cb26a5
    openwrt,v25.12.6,936801c4489b02ad39eadd1a9b26d38dd3a40e0f
    ptxdist,ptxdist-2026.10.0,25578c25031573977db826d12d05156574cc2898
    soletta,v2_rc2,5ca6d6a70bead00caf154b445755be94f3f68099
    tizenrt,v3.1_PRE,2d8977a265446a112f798fd9ca9de9c7f38ee1fa
    toybox,0.8.15,6a0c0ef5eeb2c43e4feef9781398c1718b8bddcb
    u-boot,v2026.10,04221f81e6b92681ed699d0fb380ef202e8a16fd
    uclibc-ng,v1.0.59,6246033750a5fc54e596e44656f710b6d8043e9a
    uclibc,v0.9.33.2,ca1c74d67dd115d059a875150e10b8560a9c35a8
    uclibcxx,,6687fc9276fa52defaf8592f2001c19b826aec93,75186445c1abab4db8124251a914310b565e3b2b
    uclinux-dist,release/v2.1-p1,3943b15c6eb3842394d4f65db3eeabbba77f5529
    unikraft,RELEASE-0.21.0,359307a2a4cc9c1feb22683d841650902b799e4d
    xvisor,v0.3.2,ddbfcd6aee19ba3e2687f18f1d246744edad3495
)

# number of parallel jobs in miscellaneous stages, defaults to the available CPU cores
JOBS_MISC=$(cpu-cores)

# leave 5% memory for the host
MEMORY_LIMIT=$(( MEMORY_LIMIT * 95 / 100 ))

# allow one heavy job per two logical cores and at least 8 GiB per job
MIN_PROCESS_MEMORY=8
CPU_JOBS=$(( $(cpu-cores) / 2 ))
MEMORY_JOBS=$(( MEMORY_LIMIT / MIN_PROCESS_MEMORY ))
JOBS_HARD=$(( CPU_JOBS < MEMORY_JOBS ? CPU_JOBS : MEMORY_JOBS ))
if (( JOBS_HARD < 1 )); then JOBS_HARD=1; fi

# divide the container memory evenly among parallel processes
PROCESS_MEMORY_LIMIT=$(( MEMORY_LIMIT / JOBS_HARD ))

# if is-testing; then
#     SOLVE_TIMEOUT=10 # todo
# fi

# disable certain problematic combinations of system and extractor
add-restrictions-payload-file restrictions.csv

# register Jupyter notebooks for later execution (e.g., for plotting results)
# add-payload-file 3a-extraction.ipynb
# add-payload-file 3b-transformation.ipynb
# add-payload-file 4-configurability.ipynb
# ...

# define which systems are analyzed in each pass of the experiment
experiment-systems() {
    add-kconfig-history(system, to=, branch=, force_sample=, options...) {
        if has-command add-"${system}"-kconfig-tags; then
            add-"${system}"-kconfig-tags --to "$to" "${options[@]}"
            [[ -z $force_sample ]] && return
        fi
        add-"${system}"-kconfig-sample --branch "$branch" "${options[@]}"
    }

    local system_spec system to branch latest_extracted
    if in-pass 3a-extraction; then
        # extract feature models for all analyzed systems
        for system_spec in "${SYSTEMS_SPECS[@]}"; do
            IFS=, read -r system to branch latest_extracted <<< "$system_spec"
            local options=()
            if [[ $system == linux ]]; then
                options=(--architecture all) # for linux, we want to extract all architectures (not just x86)
            fi
            add-kconfig-history "$system" "$to" "$branch" y "${options[@]}"
        done
    elif in-pass 3b-transformation; then
        # use the latest pinned release, or the latest sampled revision that was extracted in the previous pass
        for system_spec in "${SYSTEMS_SPECS[@]}"; do
            IFS=, read -r system to branch latest_extracted <<< "$system_spec"
            add-"${system}"-kconfig --revision "${to:-${latest_extracted:-$branch}}"
        done
    elif in-pass 4a-configurability-linux; then
        # analyze all tagged revisions and architectures of the Linux kernel
        for system_spec in "${SYSTEMS_SPECS[@]}"; do
            IFS=, read -r system to branch latest_extracted <<< "$system_spec"
            if [[ $system == linux ]]; then
                add-linux-kconfig-tags --to "$to" --architecture all
            fi
        done
    elif in-pass 4b-configurability-other; then
        # analyze all tagged and sampled revisions of every non-Linux system
        for system_spec in "${SYSTEMS_SPECS[@]}"; do
            IFS=, read -r system to branch latest_extracted <<< "$system_spec"
            if [[ $system != linux ]]; then
                add-kconfig-history "$system" "$to" "$branch" y
            fi
        done
    elif in-pass 5a-scalability-linux; then
        # choose the last tagged release of Linux for each year from 2002-2026,
        # which can then be analyzed with the corresponding year's SAT competition solver
        for system_spec in "${SYSTEMS_SPECS[@]}"; do
            IFS=, read -r system to branch latest_extracted <<< "$system_spec"
            if [[ $system == linux ]]; then
                for architecture in x86 arm; do
                    add-linux-kconfig-revisions \
                        --revisions "$(linux-tags \
                            | stop-at-revision "$to" \
                            | git-last-revision-per-year --system linux --from 2002 --to 2026)" \
                        --architecture "$architecture"
                done
            fi
        done
    elif in-pass 5b-scalability-other; then
        # choose the last tagged or sampled revision of each system that is not Linux
        for system_spec in "${SYSTEMS_SPECS[@]}"; do
            IFS=, read -r system to branch latest_extracted <<< "$system_spec"
            if [[ $system != linux ]]; then
                add-"${system}"-kconfig-revisions \
                    --revisions "$({
                        if has-command "${system}"-tags; then
                            "${system}"-tags | stop-at-revision "$to"
                        fi
                        memoize-global git-sample-commits \
                            --system "$system" \
                            --interval "$(interval yearly)" \
                            --branch "$branch"
                    } | git-last-revision-per-year --system "$system" --from 2002 --to 2026)"
            fi
        done
    elif in-pass 6-differences; then
        # analyze all tagged neighboring-revision pairs, if any, or use a yearly sample
        for system_spec in "${SYSTEMS_SPECS[@]}"; do
            IFS=, read -r system to branch latest_extracted <<< "$system_spec"
            add-kconfig-history "$system" "$to" "$branch"
        done
    fi
}

experiment-test-systems(__NO_CI__) {
    : # todo
}

# define the stages of the experiment, which are executed in order for each pass
experiment-stages() {
    local extract_timeout=1200 # timeout for feature-model extraction in seconds
    local extract_iterations=1 # default number of iterations for feature-model extraction
    if in-pass 5a-scalability-linux || in-pass 5b-scalability-other; then
        extract_iterations=3 # some SAT solvers are sensitive to clause order
    fi

    if ! in-first-pass; then
        # we can reuse these stages in later passes for a considerable speedup
        reuse-stage-from-previous-pass --stage clone-systems
        reuse-stage-from-previous-pass --stage read-statistics
        # --will-resume causes recomputation of the necessary models for the current pass
        # --exclude forces iterated re-extraction for scalability experiments
        reuse-stage-from-previous-pass \
            --stage extract-kconfig-models \
            --will-resume y \
            --exclude 5a-scalability-linux 5b-scalability-other
        reuse-stage-from-previous-pass \
            --stage escape-model-constraints \
            --will-resume y \
            --exclude 3a-extraction
    fi

    # first, clone the repositories of all analyzed systems
    clone-systems

    # read statistics (i.e., committer dates and source lines of code)
    read-statistics

    # extract all feature models requested in experiment-systems()
    extract-kconfig-models \
        --with-kconfigreader "$extract_iterations" \
        --with-kclause "$extract_iterations" \
        --timeout "$extract_timeout" \
        --date-prefix "$(date-format time)"
    join-into read-statistics extract-kconfig-models

    # preserve constraints and variable names across all downstream analyses
    if ! in-pass 3a-extraction; then
        escape-model-constraints
    fi

    # move on to the specific computations of each individual pass (implemented below)
    experiment-stages-"$PASS"

    # finally, execute the chapter notebook to generate plots and tables
    # run-jupyter-notebook \
    #     --input transform-to-dimacs,solve-sat,solve-sharp-sat \
    #     --payload-file evaluation.ipynb
    # run-jupyter-notebook \
    #     --input read-statistics,read-linux-architectures,read-configs,extract-kconfig-models,transform-to-dimacs,transform-dimacs-to-backbone-dimacs,solve-sharp-sat,compute-feature-statistics \
    #     --payload-file evaluation.ipynb
    # run-jupyter-notebook \
    #     --input transform-to-dimacs,solve-sat \
    #     --payload-file evaluation.ipynb
}

# requires about 2d17h to run and 266G of disk space
experiment-stages-3a-extraction() {
    : # this pass has no specific computations
}

# requires about 1d5h to run and 271G of disk space (including 3a-extraction)
experiment-stages-3b-transformation() {
    local transform_iterations=3 # number of iterations for CNF transformation
    local transform_timeout=180 # timeout for CNF transformation in seconds
    local format_timeout=1200 # timeout for intermediate input-format conversion
    local solve_timeout=300 # timeout for model counting in seconds
    local sample_num_features=3 # number of randomly sampled feature queries
    local sample_seed=20261026 # fixed seed for reproducible random samples

    local sat_solver_specs=(
        sat-competition/02-zchaff,solver,sat
        sat-competition/03-Forklift,solver,sat
        sat-competition/04-zchaff,solver,sat
        sat-competition/05-SatELiteGTI.sh,solver,sat
        sat-competition/06-MiniSat,solver,sat
        sat-competition/07-RSat.sh,solver,sat
        sat-competition/08-MiniSat,solver,sat
        sat-competition/09-precosat,solver,sat
        sat-competition/10-CryptoMiniSat,solver,sat
        sat-competition/11-glucose.sh,solver,sat
        sat-competition/12-glucose.sh,solver,sat
        sat-competition/13-lingeling-aqw,solver,sat
        sat-competition/14-lingeling-ayv,solver,sat
        sat-competition/15-abcdSAT,solver,sat
        sat-competition/16-MapleCOMSPS_DRUP,solver,sat
        sat-competition/17-Maple_LCM_Dist,solver,sat
        sat-competition/18-MapleLCMDistChronoBT,solver,sat
        sat-competition/19-MapleLCMDiscChronoBT-DL-v3,solver,sat
        sat-competition/20-Kissat-sc2020-sat,solver,sat
        sat-competition/21-Kissat_MAB,solver,sat
        sat-competition/22-kissat_MAB-HyWalk,solver,sat
        sat-competition/23-sbva_cadical.sh,solver,sat
        sat-competition/24-kissat-sc2024,solver,sat
        sat-competition/25-AE_kissat2025_MAB,solver,sat
        sat-competition/26-lymphosat.sh,solver.lymphosat,sat
        other/SAT4J.235.sh,solver,sat
    )

    local sharp_sat_solver_specs=(
        emse-2023/countAntom,solver,sharp-sat
        emse-2023/dSharp,solver,sharp-sat
        emse-2023/sharpSAT,solver,sharp-sat
        mcc-2026/d4/d4.sh,solver.24,sharp-sat
        mcc-2026/ganak.sh,solver,sharp-sat-mcc22
    )

    # transform prepared models into CNF
    transform-to-dimacs \
        --input escape-model-constraints \
        --with-featureide "$transform_iterations" \
        --with-kconfigreader "$transform_iterations" \
        --with-z3 "$transform_iterations" \
        --with-clausy "$transform_iterations" \
        --clausy-options "-t cnf-tseitin" \
        --format-timeout "$format_timeout" \
        --timeout "$transform_timeout" \
        --jobs "$JOBS_HARD"
    join-into escape-model-constraints transform-to-dimacs

    # prepare feature samples for later solving
    compute-constrained-features \
        --input escape-model-constraints \
        --jobs "$JOBS_MISC"
    filter-dimacs-features \
        --input compute-constrained-features \
        --extension constrained.features \
        --jobs "$JOBS_MISC"
    compute-random-sample \
        --input filter-dimacs-features \
        --output feature-sample \
        --extension constrained.features \
        --size "$sample_num_features" \
        --seed "$sample_seed" \
        --jobs "$JOBS_MISC"

    # solve various SAT and #SAT queries on the transformed CNF formulas
    local kind query_spec query_name query_iterator
    local query_specs solver_specs solve_args solve_stages
    for kind in sat sharp-sat; do
        if [[ $kind == sat ]]; then
            query_specs=("void;" "core;core" "dead;dead")
            solver_specs=("${sat_solver_specs[@]}")
        else
            query_specs=("feature-model-cardinality;" "feature-cardinality;dead")
            solver_specs=("${sharp_sat_solver_specs[@]}")
        fi
        solve_stages=()
        for query_spec in "${query_specs[@]}"; do
            query_name=${query_spec%%;*}
            query_iterator=${query_spec#*;}
            solve_args=(
                --kind "$kind"
                --query "$query_name"
                --timeout "$solve_timeout"
                --jobs "$JOBS_HARD"
            )
            if [[ -n $query_iterator ]]; then
                solve_args+=(
                    --input "$(mount-dimacs-input),$(mount-query-sample feature-sample)"
                    --query-iterator "$(to-lambda "query-$query_iterator" constrained.features)"
                )
            fi
            solve "${solve_args[@]}" --solver-specs "${solver_specs[@]}"
            solve_stages+=("solve-$query_name-$kind")
        done
        aggregate \
            --output "solve-$kind" \
            --inputs "${solve_stages[@]}"
    done
}

experiment-stages-4-configurability(is_linux) {
    local transform_timeout=600 # timeout for CNF and backbone transformation in seconds
    local solve_timeout=3600 # timeout for model counting in seconds
    local solve_attempts=4 # how many successive attempts without a count are allowed before giving up and moving on

    local sharp_sat_solver_specs=(
        mcc-2026/d4/d4.sh,solver.24,sharp-sat
        mcc-2022/SharpSAT-td+Arjun/SharpSAT-td+Arjun.sh,solver,sharp-sat-mcc22
    )

    # transform extracted feature models into CNF
    transform-to-dimacs \
        --input escape-model-constraints \
        --with-z3 y \
        --timeout "$transform_timeout" \
        --jobs "$JOBS_HARD"
    join-into extract-kconfig-models transform-to-dimacs

    # compute unconstrained features and backbone (for counting the number of features)
    compute-unconstrained-features --jobs "$JOBS_MISC"
    transform-dimacs-to-backbone-dimacs-with \
        --transformer cadiback \
        --timeout "$transform_timeout" \
        --jobs "$JOBS_HARD"
    join-into transform-to-dimacs transform-dimacs-to-backbone-dimacs
    compute-backbone-features --jobs "$JOBS_MISC"

    # follow each independent history sequentially
    # group Linux by architecture, other histories by extractor and system
    local attempt_grouper=system-attempt-grouper
    [[ $is_linux == y ]] && attempt_grouper=linux-attempt-grouper
    attempt_grouper=$(to-lambda "$attempt_grouper")

    # solve #SAT (for counting the number of configurations)
    solve \
        --input transform-dimacs-to-backbone-dimacs \
        --input-extension backbone.dimacs \
        --kind sharp-sat \
        --timeout "$solve_timeout" \
        --jobs "$JOBS_HARD" \
        --attempts "$solve_attempts" \
        --attempt-grouper "$attempt_grouper" \
        --order-field committer_date_unix \
        --solver-specs "${sharp_sat_solver_specs[@]}"
    join-into transform-dimacs-to-backbone-dimacs solve-sharp-sat

    # read generic Kconfig declarations and derive reusable feature statistics
    read-configs
    compute-feature-statistics --variable-name-map-input escape-model-constraints

    # read additional Linux-specific information for later analysis
    if [[ $is_linux == y ]]; then
        read-linux-architectures
        join-into read-statistics read-linux-architectures
    fi
}

experiment-stages-4a-configurability-linux() {
    experiment-stages-4-configurability --is-linux y
}

experiment-stages-4b-configurability-other() {
    experiment-stages-4-configurability --is-linux n
}

experiment-stages-5-scalability(is_linux) {
    local transform_timeout=600 # timeout for CNF transformation in seconds
    local solve_timeout=300 # timeout for SAT solvers in seconds (rarely needed)
    local iterations=3 # number of iterations for extraction and transformation
    local solve_iterations=3 # number of iterations for SAT solving

    local solver_specs=(
        sat-museum/limmat-2002,solver,sat
        sat-museum/berkmin-2003.sh,solver,sat
        sat-museum/zchaff-2004,solver,sat
        sat-museum/satelite-gti-2005.sh,solver,sat
        sat-museum/minisat-2006,solver,sat
        sat-museum/rsat-2007.sh,solver,sat
        sat-museum/minisat-2008,solver,sat
        sat-museum/precosat-2009,solver,sat
        sat-museum/cryptominisat-2010,solver,sat
        sat-museum/glucose-2011.sh,solver,sat
        sat-museum/glucose-2012.sh,solver,sat
        sat-museum/lingeling-2013,solver,sat
        sat-museum/lingeling-2014,solver,sat
        sat-museum/abcdsat-2015.sh,solver,sat
        sat-museum/maple-comsps-drup-2016,solver,sat
        sat-museum/maple-lcm-dist-2017,solver,sat
        sat-museum/maple-lcm-dist-cb-2018,solver,sat
        sat-museum/maple-lcm-disc-cb-dl-v3-2019,solver,sat
        sat-museum/kissat-2020,solver,sat
        sat-museum/kissat-mab-2021,solver,sat
        sat-museum/kissat-mab-hywalk-2022,solver,sat
        sat-competition/23-sbva_cadical.sh,solver,sat
        sat-competition/24-kissat-sc2024,solver,sat
        sat-competition/25-AE_kissat2025_MAB,solver,sat
        sat-competition/26-lymphosat.sh,solver.lymphosat,sat
        other/SAT4J.210.sh,solver,sat
        other/SAT4J.231.sh,solver,sat
        other/SAT4J.235.sh,solver,sat
    )

    if [[ $is_linux == y ]]; then
        solver_specs+=(
            sat-competition/02-zchaff,solver,sat
            sat-competition/03-Forklift,solver,sat
            sat-competition/04-zchaff,solver,sat
            sat-competition/05-SatELiteGTI.sh,solver,sat
            sat-competition/06-MiniSat,solver,sat
            sat-competition/07-RSat.sh,solver,sat
            sat-competition/08-MiniSat,solver,sat
            sat-competition/09-precosat,solver,sat
            sat-competition/10-CryptoMiniSat,solver,sat
            sat-competition/11-glucose.sh,solver,sat
            sat-competition/12-glucose.sh,solver,sat
            sat-competition/13-lingeling-aqw,solver,sat
            sat-competition/14-lingeling-ayv,solver,sat
            sat-competition/15-abcdSAT,solver,sat
            sat-competition/16-MapleCOMSPS_DRUP,solver,sat
            sat-competition/17-Maple_LCM_Dist,solver,sat
            sat-competition/18-MapleLCMDistChronoBT,solver,sat
            sat-competition/19-MapleLCMDiscChronoBT-DL-v3,solver,sat
            sat-competition/20-Kissat-sc2020-sat,solver,sat
            sat-competition/21-Kissat_MAB,solver,sat
            sat-competition/22-kissat_MAB-HyWalk,solver,sat
        )
    fi

    # transform extracted feature models into CNF
    # we don't iterate Z3 because it is fully deterministic
    transform-to-dimacs \
        --input escape-model-constraints \
        --with-kconfigreader "$iterations" \
        --with-z3 y \
        --timeout "$transform_timeout" \
        --jobs "$JOBS_HARD"
    join-into extract-kconfig-models transform-to-dimacs

    # solve SAT
    solve \
        --kind sat \
        --iterations "$solve_iterations" \
        --timeout "$solve_timeout" \
        --jobs "$JOBS_HARD" \
        --solver-specs "${solver_specs[@]}"
}

experiment-stages-5a-scalability-linux() {
    experiment-stages-5-scalability --is-linux y
}

experiment-stages-5b-scalability-other() {
    experiment-stages-5-scalability --is-linux n
}

experiment-stages-6-differences() {
    local diff_iterations=3
    local diff_timeout=300
    local diff_attempts=3

    # prepare for differencing by computing pairs of non-duplicate versions to difference
    remove-duplicate-files \
        --input escape-model-constraints \
        --file-field model_file
    compute-file-pairs \
        --input escape-model-constraints \
        --file-field model_file \
        --group-field extractor_system

    # compute differences between feature models using clausy
    # (see details on the evaluation runs in src/docker/clausy/scripts/evaluate_diff.sh)
    diff-with-clausy \
        --input escape-model-constraints \
        --file-field model_file \
        --iterations "$diff_iterations" \
        --timeout "$diff_timeout" \
        --attempts "$diff_attempts" \
        --group-field extractor_system \
        --jobs "$JOBS_HARD"
}
