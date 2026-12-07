#!/bin/bash
# convenience functions for defining commonly used stages
# we do not define these directly here to not shadow functions defined elsewhere (as these stages are only needed in the host environment)

define-stages() {
    # clone the systems specified in the experiment file
    clone-systems() {
        run --output clone-systems --resumable y
    }

    # reads some system-defined property of a revision with a system-specific reader
    read-property(output, system, reader, field) {
        run --output "$output" --command read-property "$system" "$reader" "$field"
    }

    # extracts configuration options of revisions
    read-configs(input=, output=read-configs) {
        run --input "$input" --output "$output" --command read-configs-helper
    }

    # read basic statistics for each system
    read-statistics(input=, options=) {
        run --input "$input" --output read-statistics --command read-statistics "$options"
    }

    # extracts a ZIP payload into a reusable stage
    extract-zip(payload_file, output=extract-zip) {
        run \
            --image util \
            --output "$output" \
            --command extract-zip \
            --payload-file "$payload_file"
    }

    # extracts kconfig models with the given extractor
    extract-kconfig-models-with(extractor, input=, output=, iterations=1, iteration_field=, options=, timeout=0, date_prefix=) {
        output="${output:-extract-kconfig-models-with-$extractor}"
        iterate \
            --iterations "$iterations" \
            --iteration-field "$iteration_field" \
            --file-fields binding_file,model_file \
            --image "$extractor" \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command "extract-kconfig-models-with-$extractor" \
            --options "$options" \
            --timeout "$timeout" \
            --date-prefix "$date_prefix"
    }

    # extracts kconfig models with kconfigreader, kclause, configfix, and/or kconfirm-smt
    # configfix and kconfirm-smt are disabled by default, because they are experimental and Linux-only, respectively
    extract-kconfig-models(input=, output=extract-kconfig-models, iteration_field=, options=, timeout=0, with_kconfigreader=, with_kclause=, with_configfix=, with_kconfirm_smt=, date_prefix=) {
        if [[ -z $with_kconfigreader ]] && [[ -z $with_kclause ]] && [[ -z $with_configfix ]] && [[ -z $with_kconfirm_smt ]]; then
            with_kconfigreader=y
            with_kclause=y
            with_configfix=n
            with_kconfirm_smt=n
        fi
        [[ $with_kconfigreader == n ]] && with_kconfigreader=
        [[ $with_kconfigreader == y ]] && with_kconfigreader=1
        [[ $with_kclause == n ]] && with_kclause=
        [[ $with_kclause == y ]] && with_kclause=1
        [[ $with_configfix == n ]] && with_configfix=
        [[ $with_configfix == y ]] && with_configfix=1
        [[ $with_kconfirm_smt == n ]] && with_kconfirm_smt=
        [[ $with_kconfirm_smt == y ]] && with_kconfirm_smt=1
        local inputs=()

        [[ -n $with_kconfigreader ]] && inputs+=("extract-kconfig-models-with-kconfigreader")
        [[ -n $with_kclause ]] && inputs+=("extract-kconfig-models-with-kclause")
        [[ -n $with_configfix ]] && inputs+=("extract-kconfig-models-with-configfix")
        [[ -n $with_kconfirm_smt ]] && inputs+=("extract-kconfig-models-with-kconfirm-smt")

        if stage-files-moved-from "$output"; then
            # the following is needed in case that we are in a multipass experiment
            # that reuses the extracted models of a previous pass as input for this pass
            # (i.e., when reuse-stage-from-pass is called before extract-kconfig-models)
            # this is needed because the final aggregate consumed its constituent stages,
            # and they cannot be reconstructed easily, and this code avoids us needing to do this
            run \
                --image util \
                --output "$output" \
                --resumable y \
                --command reuse-extracted-kconfig-models \
                --options "$options" \
                --extractors "${inputs[@]}"
        else
            if [[ -n $with_kconfigreader ]]; then
                extract-kconfig-models-with \
                    --extractor kconfigreader \
                    --input "$input" \
                    --iterations "$with_kconfigreader" \
                    --iteration-field "$iteration_field" \
                    --options "$options" \
                    --timeout "$timeout" \
                    --date-prefix "$date_prefix"
            fi

            if [[ -n $with_kclause ]]; then
                extract-kconfig-models-with \
                    --extractor kclause \
                    --input "$input" \
                    --iterations "$with_kclause" \
                    --iteration-field "$iteration_field" \
                    --options "$options" \
                    --timeout "$timeout" \
                    --date-prefix "$date_prefix"
            fi

            if [[ -n $with_configfix ]]; then
                extract-kconfig-models-with \
                    --extractor configfix \
                    --input "$input" \
                    --iterations "$with_configfix" \
                    --iteration-field "$iteration_field" \
                    --options "$options" \
                    --timeout "$timeout" \
                    --date-prefix "$date_prefix"
            fi

            if [[ -n $with_kconfirm_smt ]]; then
                extract-kconfig-models-with \
                    --extractor kconfirm-smt \
                    --input "$input" \
                    --iterations "$with_kconfirm_smt" \
                    --iteration-field "$iteration_field" \
                    --options "$options" \
                    --timeout "$timeout" \
                    --date-prefix "$date_prefix"
            fi

            # aggregate all extracted models in one stage
            aggregate \
                --output "$output" \
                --stage-field extractor \
                --file-fields binding_file,model_file \
                --inputs "${inputs[@]}"
        fi

        # inject any payload files specified in experiment-systems (e.g., additional UVL files)
        run-transient-unless \
            --file "$output/.payload_files_injected" \
            --input "$output" \
            --command inject-payload-files-after-extraction
    }

    # extracts kconfig hierarchies with kconfiglib
    extract-kconfig-hierarchies-with-kconfiglib(main_input=, uvl_input=, unconstrained_features_input=, output=extract-kconfig-hierarchies-with-kconfiglib, timeout=0) {
        run \
            --image kconfiglib \
            --input "$(mount-for-hierarchy-extraction "$main_input" "$uvl_input" "$unconstrained_features_input")" \
            --output "$output" \
            --command extract-kconfig-hierarchies-with-kconfiglib \
            --timeout "$timeout"
    }

    # encodes model variable names to avoid parsing issues in various tools
    escape-model-constraints(input=extract-kconfig-models, output=escape-model-constraints) {
        run \
            --image util \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command escape-model-constraints
    }

    # transforms model files with FeatJAR
    transform-with-featjar(transformer, output_extension, input=extract-kconfig-models, command=transform-with-featjar, timeout=0, jobs=1, iterations=1, iteration_field=) {
        # shellcheck disable=SC2128
        iterate \
            --iterations "$iterations" \
            --iteration-field "$iteration_field" \
            --file-fields "${output_extension}_file" \
            --image featjar \
            --input "$input" \
            --output "$transformer" \
            --resumable y \
            --command "$command" \
            --input-extension model \
            --output-extension "$output_extension" \
            --transformer "$transformer" \
            --timeout "$timeout" \
            --jobs "$jobs"
    }

    # transforms model files to DIMACS with FeatJAR
    transform-to-dimacs-with-featjar(transformer, input=extract-kconfig-models, timeout=0, jobs=1, iterations=1, iteration_field=) {
        transform-with-featjar \
            --command transform-to-dimacs-with-featjar \
            --output-extension dimacs \
            --input "$input" \
            --transformer "$transformer" \
            --timeout "$timeout" \
            --jobs "$jobs" \
            --iterations "$iterations" \
            --iteration-field "$iteration_field"
    }

    # transforms model files to DIMACS using clausy
    transform-to-dimacs-with-clausy(input=extract-kconfig-models, output=transform-to-dimacs-with-clausy, options=, timeout=0, jobs=1, iterations=1, iteration_field=) {
        iterate \
            --iterations "$iterations" \
            --iteration-field "$iteration_field" \
            --file-fields dimacs_file \
            --image clausy \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command transform-to-dimacs-with-clausy \
            --options "$options" \
            --timeout "$timeout" \
            --jobs "$jobs"
    }

    # transforms model files to DIMACS
    # this allows to flexibly enable (repeated or single iterations of) the desired CNF transformations
    # some of these transformations are fully deterministic and need not be iterated (e.g., Z3), while KConfigReader is NOT deterministic
    # FeatJAR is disabled by default, because it is experimental
    transform-to-dimacs(input=extract-kconfig-models, output=transform-to-dimacs, timeout=0, jobs=1, iteration_field=, with_featureide=, with_featjar=, with_kconfigreader=, with_z3=, with_clausy=, clausy_options=, format_timeout=) {
        # allow input preparation a separate budget without changing CNF transformation limits
        format_timeout=${format_timeout:-$timeout}
        if [[ -z $with_featureide ]] && [[ -z $with_featjar ]] && [[ -z $with_kconfigreader ]] && [[ -z $with_z3 ]] && [[ -z $with_clausy ]]; then
            with_featureide=y
            with_featjar=n
            with_kconfigreader=y
            with_z3=y
        fi
        [[ $with_featureide == n ]] && with_featureide=
        [[ $with_featureide == y ]] && with_featureide=1
        [[ $with_featjar == n ]] && with_featjar=
        [[ $with_featjar == y ]] && with_featjar=1
        [[ $with_kconfigreader == n ]] && with_kconfigreader=
        [[ $with_kconfigreader == y ]] && with_kconfigreader=1
        [[ $with_z3 == n ]] && with_z3=
        [[ $with_z3 == y ]] && with_z3=1
        [[ $with_clausy == n ]] && with_clausy=
        [[ $with_clausy == y ]] && with_clausy=1
        local inputs=()

        # distributive tranformation with FeatureIDE (does not scale to large formulas)
        if [[ -n $with_featureide ]]; then
            transform-to-dimacs-with-featjar \
                --transformer transform-to-dimacs-with-featureide \
                --input "$input" \
                --timeout "$timeout" \
                --jobs "$jobs" \
                --iterations "$with_featureide" \
                --iteration-field "$iteration_field"
            inputs+=("transform-to-dimacs-with-featureide")
        fi

        # distributive tranformation with FeatJAR (does not scale to large formulas)
        if [[ -n $with_featjar ]]; then
            transform-to-dimacs-with-featjar \
                --transformer transform-to-dimacs-with-featjar \
                --input "$input" \
                --timeout "$timeout" \
                --jobs "$jobs" \
                --iterations "$with_featjar" \
                --iteration-field "$iteration_field"
            inputs+=("transform-to-dimacs-with-featjar")
        fi

        if [[ -n $with_kconfigreader ]]; then
            # intermediate format for CNF transformation with KConfigReader
            transform-with-featjar \
                --transformer transform-to-model-with-featureide \
                --output-extension featureide.model \
                --input "$input" \
                --timeout "$format_timeout" \
                --jobs "$jobs"
            # Plaisted-Greenbaum CNF tranformation with KConfigReader (preserves satisfiability, but not model count)
            iterate \
                --iterations "$with_kconfigreader" \
                --iteration-field "$iteration_field" \
                --file-fields dimacs_file \
                --image kconfigreader \
                --input transform-to-model-with-featureide \
                --output transform-to-dimacs-with-kconfigreader \
                --resumable y \
                --command transform-to-dimacs-with-kconfigreader \
                --input-extension featureide.model \
                --timeout "$timeout" \
                --jobs "$jobs"
            join-into transform-to-model-with-featureide transform-to-dimacs-with-kconfigreader
            inputs+=("transform-to-dimacs-with-kconfigreader")
        fi

        if [[ -n $with_z3 ]]; then
            # intermediate format for CNF transformation with Z3
            transform-with-featjar \
                --transformer transform-to-smt-with-z3 \
                --output-extension smt \
                --input "$input" \
                --timeout "$format_timeout" \
                --jobs "$jobs"
            # Tseitin CNF tranformation with Z3 (preserves satisfiability and model count)
            iterate \
                --iterations "$with_z3" \
                --iteration-field "$iteration_field" \
                --file-fields dimacs_file \
                --image z3 \
                --input transform-to-smt-with-z3 \
                --output transform-smt-to-dimacs-with-z3 \
                --resumable y \
                --command transform-smt-to-dimacs-with-z3 \
                --timeout "$timeout" \
                --jobs "$jobs"
            join-into transform-to-smt-with-z3 transform-smt-to-dimacs-with-z3
            inputs+=("transform-smt-to-dimacs-with-z3")
        fi

        if [[ -n $with_clausy ]]; then
            # Tseitin or distributive CNF transformation with clausy (options configurable, default: Tseitin)
            iterate \
                --iterations "$with_clausy" \
                --iteration-field "$iteration_field" \
                --file-fields dimacs_file \
                --image clausy \
                --input "$input" \
                --output transform-to-dimacs-with-clausy \
                --resumable y \
                --command transform-to-dimacs-with-clausy \
                --options "$clausy_options" \
                --timeout "$timeout" \
                --jobs "$jobs"
            inputs+=("transform-to-dimacs-with-clausy")
        fi

        aggregate \
            --output "$output" \
            --directory-field dimacs_transformer \
            --file-fields dimacs_file \
            --inputs "${inputs[@]}"
    }

    # transforms model files to UVL
    transform-to-uvl(input=extract-kconfig-models, timeout=0, jobs=1, iterations=1, iteration_field=) {
        transform-with-featjar \
            --transformer transform-to-uvl-with-featureide \
            --output-extension uvl  \
            --input "$input" \
            --timeout "$timeout" \
            --jobs "$jobs" \
            --iterations "$iterations" \
            --iteration-field "$iteration_field"
    }

    # transforms model files to XML
    transform-to-xml(input=extract-kconfig-models, timeout=0, jobs=1, iterations=1, iteration_field=) {
        transform-with-featjar \
            --transformer transform-to-xml-with-featureide \
            --output-extension xml  \
            --input "$input" \
            --timeout "$timeout" \
            --jobs "$jobs" \
            --iterations "$iterations" \
            --iteration-field "$iteration_field"
    }

    # visualize community structure of DIMACS files as a JPEG file
    draw-community-structure-with-satgraf(input=transform-to-dimacs, output=draw-community-structure-with-satgraf, timeout=0, jobs=1) {
        run \
            --image satgraf \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command draw-community-structure-with-satgraf \
            --timeout "$timeout" \
            --jobs "$jobs"
    }

    # compute DIMACS files with explicit backbone using kissat or cadiback
    transform-dimacs-to-backbone-dimacs-with(transformer, input=transform-to-dimacs, output=transform-dimacs-to-backbone-dimacs, timeout=0, jobs=1) {
        if [[ $transformer == cadiback ]]; then
            local image=cadiback
        elif [[ $transformer == kissat ]]; then
            local image=solver
        else
            error "Unknown backbone transformer: $transformer"
        fi
        run \
            --image "$image" \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command transform-dimacs-to-backbone-dimacs-with \
            --transformer "$transformer" \
            --timeout "$timeout" \
            --jobs "$jobs"
    }

    # compute model features that mentioned in a feature model
    compute-model-features(input=extract-kconfig-models, output=compute-model-features, timeout=0, jobs=1) {
        run \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command compute-features \
            --kind model \
            --timeout "$timeout" \
            --jobs "$jobs"
    }

    # compute constrained features that are mentioned in a .model file
    compute-constrained-features(input=extract-kconfig-models, output=compute-constrained-features, timeout=0, jobs=1) {
        run \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command compute-features \
            --kind constrained \
            --timeout "$timeout" \
            --jobs "$jobs"
    }

    # compute unconstrained features that are not mentioned in a .model file
    compute-unconstrained-features(input=extract-kconfig-models, output=compute-unconstrained-features, timeout=0, jobs=1) {
        run \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command compute-features \
            --kind unconstrained \
            --timeout "$timeout" \
            --jobs "$jobs"
    }

    # compute features in the backbone of DIMACS files
    compute-backbone-features(input=transform-dimacs-to-backbone-dimacs, output=compute-backbone-features, timeout=0, jobs=1) {
        run \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command compute-features \
            --kind backbone \
            --timeout "$timeout" \
            --jobs "$jobs"
    }

    # gather detailed feature information from KConfig-extracted feature models and Z3-produced backbone DIMACS
    compute-feature-statistics(models_input=extract-kconfig-models, configs_input=read-configs, unconstrained_features_input=compute-unconstrained-features, backbone_dimacs_input=transform-dimacs-to-backbone-dimacs, backbone_features_input=compute-backbone-features, variable_name_map_input=, output=compute-feature-statistics) {
        local inputs="models=$models_input,configs=$configs_input,unconstrained_features=$unconstrained_features_input,backbone_dimacs=$backbone_dimacs_input,backbone_features=$backbone_features_input"
        [[ -n $variable_name_map_input ]] && inputs+=",variable_name_map=$variable_name_map_input"
        run \
            --input "$inputs" \
            --output "$output" \
            --command compute-feature-statistics
    }

    # computes neighboring pairs of files from the given field of the input stage
    compute-file-pairs(file_field, group_field=, input=extract-kconfig-models, output=compute-file-pairs) {
        run \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command compute-file-pairs \
            --file-field "$file_field" \
            --group-field "$group_field"
    }

    # filters feature lists to features that occur in every corresponding DIMACS file
    filter-dimacs-features(input, dimacs_input=transform-to-dimacs, output=filter-dimacs-features, extension, jobs=1) {
        run \
            --input "$MAIN_INPUT_KEY=$input,$DIMACS_FILTER_INPUT_KEY=$dimacs_input" \
            --output "$output" \
            --resumable y \
            --command filter-dimacs-features \
            --extension "$extension" \
            --jobs "$jobs"
    }

    # compute a random sample of some input stage with line-delimited output (e.g., feature lists)
    compute-random-sample(input, output=compute-random-sample, extension, size=1, t_wise=1, separator=, seed=, timeout=0, jobs=1) {
        run \
            --input "$input" \
            --output "$output" \
            --resumable y \
            --command compute-random-sample \
            --extension "$extension" \
            --size "$size" \
            --t-wise "$t_wise" \
            --separator "$separator" \
            --seed "$seed" \
            --timeout "$timeout" \
            --jobs "$jobs"
    }

    # solve DIMACS files
    solve(kind, query=, input=transform-to-dimacs, input_extension=dimacs, timeout=0, jobs=1, attempts=, attempt_grouper=, query_iterator=, iterations=1, iteration_field=, file_fields=, order_field=, solver_specs...) {
        local stages=()
        for solver_spec in "${solver_specs[@]}"; do
            local solver stage image parser
            solver=$(echo "$solver_spec" | cut -d, -f1)
            stage=${solver/$DOCKER_INPUT_DIRECTORY\/$SAT_HERITAGE_INPUT_KEY/}
            stage=${stage/run.sh/}
            stage=$(echo "$stage" | sed -E 's#[/_.+ ]+#-#g; s/^-+//; s/-+$//')
            stage=solve-${query:+$query-}${stage,,}
            image=$(echo "$solver_spec" | cut -d, -f2)
            parser=$(echo "$solver_spec" | cut -d, -f3)
            stages+=("$stage")
            iterate \
                --iterations "$iterations" \
                --iteration-field "$iteration_field" \
                --file-fields "$file_fields" \
                --image "$image" \
                --input "$input" \
                --output "$stage" \
                --resumable y \
                --command solve \
                --solver "$solver" \
                --kind "$kind" \
                --parser "$parser" \
                --input-extension "$input_extension" \
                --timeout "$timeout" \
                --jobs "$jobs" \
                --attempts "$attempts" \
                --attempt-grouper "$attempt_grouper" \
                --query-iterator "$query_iterator" \
                --order-field "$order_field"
        done
        if [[ -n $query ]]; then
            stage=$query-${stage,,}
        fi
        aggregate --output "solve-${query:+$query-}$kind" --inputs "${stages[@]}"
    }

    # solve DIMACS files for satisfiability
    # many solvers are available, which are listed below, but only few are enabled by default
    solve-sat(input=transform-to-dimacs, timeout=0, jobs=1, attempts=, attempt_grouper=, query_iterator=, iterations=1, iteration_field=, file_fields=) {
        local solver_specs=(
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
            sat-competition/26-satsuma-iter-kissat.sh,solver.24,sat
            sat-competition/26-lymphosat.sh,solver.lymphosat,sat
            sat-museum/boehm1-1992,solver,sat
            sat-museum/grasp-1997,solver,sat
            sat-museum/chaff-2001,solver,sat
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
            other/SAT4J.210.sh,solver,sat
            other/SAT4J.231.sh,solver,sat
            other/SAT4J.235.sh,solver,sat
            other/SAT4J.236.sh,solver,sat
            z3,z3,sat
        )
        solve --kind sat --input "$input" --timeout "$timeout" --jobs "$jobs" \
            --attempts "$attempts" --attempt-grouper "$attempt_grouper" \
            --query-iterator "$query_iterator" \
            --iterations "$iterations" --iteration_field "$iteration_field" --file_fields "$file_fields" \
            --solver_specs "${solver_specs[@]}"
    }

    # solve DIMACS files for model count
    # many solvers are available, which are listed below, but only few are enabled by default
    solve-sharp-sat(input=transform-to-dimacs, timeout=0, jobs=1, attempts=, attempt_grouper=, query_iterator=, iterations=1, iteration_field=, file_fields=) {
        local solver_specs=(
            emse-2023/countAntom,solver,sharp-sat
            emse-2023/d4,solver,sharp-sat
            emse-2023/dSharp,solver,sharp-sat
            emse-2023/ganak,solver,sharp-sat
            emse-2023/sharpSAT,solver,sharp-sat
            mcc-2022/c2d.sh,solver,sharp-sat-mcc22
            mcc-2022/d4.sh,solver,sharp-sat-mcc22
            mcc-2022/DPMC/DPMC.sh,solver,sharp-sat-mcc22
            mcc-2022/gpmc.sh,solver,sharp-sat-mcc22
            mcc-2022/TwG.sh,solver,sharp-sat-mcc22
            mcc-2022/SharpSAT-td+Arjun/SharpSAT-td+Arjun.sh,solver,sharp-sat-mcc22
            mcc-2022/SharpSAT-TD/SharpSAT-TD.sh,solver,sharp-sat-mcc22
            other/d4v2.sh,solver,sharp-sat
            mcc-2025/sharpSAT-TD/sharpSAT-TD.sh,solver,sharp-sat-mcc22
            mcc-2026/d4/d4.sh,solver.24,sharp-sat
            mcc-2026/ganak.sh,solver,sharp-sat-mcc22
            other/ApproxMC,solver,sharp-sat
        )
        solve --kind sharp-sat --input "$input" --timeout "$timeout" --jobs "$jobs" \
            --attempts "$attempts" --attempt-grouper "$attempt_grouper" \
            --query-iterator "$query_iterator" \
            --iterations "$iterations" --iteration_field "$iteration_field" --file_fields "$file_fields" \
            --solver_specs "${solver_specs[@]}"
    }

    # logs a specific field of a given stage's output file
    log-output-field(stage, field) {
        if [[ -f $(stage-csv "$stage") ]]; then
            log "$field: $(table-field "$(stage-csv "$stage")" "$field" | sort | uniq | tr '\n' ' ')"
        fi
    }

    # runs a Jupyter notebook
    run-jupyter-notebook(input=, output=run-jupyter-notebook, payload_file, to=html, options=) {
        # notebook inputs use stage names as keys, including a single input
        if [[ -n $input && $input != *=* && $input != *,* ]]; then
            input="$input=$input"
        fi
        run \
            --image jupyter \
            --input "$input" \
            --output "$output" \
            --command run-jupyter-notebook \
            --payload-file "$payload_file" \
            --to "$to" \
            --options "$options"
    }

    # diffs pairs of feature model files using clausy
    diff-with-clausy(file_field, input=, pair_input=, variable_map_input=, output=diff-with-clausy, iterations=1, iteration_field=, timeout=0, attempts=, group_field=, variable_map_field=, jobs=1) {
        iterate \
            --iterations "$iterations" \
            --iteration-field "$iteration_field" \
            --file-fields "" \
            --image clausy \
            --input "$(mount-for-diff "$input" "$pair_input" "$variable_map_input")" \
            --output "$output" \
            --resumable y \
            --command diff-with-clausy \
            --file-field "$file_field" \
            --timeout "$timeout" \
            --attempts "$attempts" \
            --group-field "$group_field" \
            --variable-map-field "$variable_map_field" \
            --jobs "$jobs"
    }

    # build the given image, if necessary
    build-image(image) {
        # shellcheck disable=SC2128
        run --image "$image" --output "" --command echo
    }
}
