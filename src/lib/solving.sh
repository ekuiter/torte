#!/bin/bash
# solves (and applies analyses to) files

# contains additional solvers archived by SAT heritage, which are optional due to increased size
SAT_HERITAGE_URL=https://github.com/ekuiter/torte-sat-heritage
SAT_HERITAGE_SYSTEM_NAME=sat-heritage # the directory name under which SAT heritage is cloned
SAT_HERITAGE_INPUT_KEY=sat_heritage # the name of the input key to access SAT heritage solvers
QUERY_SAMPLE_INPUT_KEY=query_sample # the name of the input key to access which feature sample to query
PAIR_INPUT_KEY=pair # the name of the input key to access the pairs stage in diff analyses
VARIABLE_MAP_INPUT_KEY=variable_map # the name of the input key containing clausy variable maps

# solves a file
# measures the solve time
# optionally applies multiple solver queries
solve-file(file, input_extension, solver_name, solver, data_fields=, data_extractor=, timeout=0, ignore_exit_code=, attempts=, attempt_grouper=, query_iterator=) {
    local input output_log attempt_file csv_line failed_attempts fail_fast command_succeeded success extracted_data
    input="$(input-directory)/$file" # the file we are going to solve (before applying the query)
    output="$(output-directory)/$(dirname "$file")/$(basename "$file")" # the input file for the solver (after applying the query)
    state="$(output-directory)/$(dirname "$file")/$(basename "$file" ".$input_extension").iterator" # the query iterator state
    query_iterator=${query_iterator:-$(to-lambda query-void)} # by default, just perform a single solver call on the given input file
    mkdir -p "$(dirname "$state")"
    output_log=$(mktemp)
    
    # skip if already solved or if a restriction applies
    if ([[ -f $(output-csv) ]] && grep -qP "^\Q$file,\E" "$(output-csv)") \
        || should-skip solve-file "" "" "" "$file"; then
        log "$solver_name: $file" "$(echo-skip)"
        return
    fi
    source-lambda "$solver"
    source-lambda "$data_extractor"
    source-lambda "$attempt_grouper"
    source-lambda "$query_iterator"

    # can only solve if the input file is present
    if is-file-empty "$input"; then
        fail_fast=y
    fi

    # determine the first solver query and prepare the first file to be solved
    next_query=$("$query_iterator" "$file" "$input" "$input_extension" "$output" "$state")

    # iterate over all queries to be solved for the given file
    while [[ -n $next_query ]]; do
        log "$solver_name: $file [$next_query]"
        if should-skip solve-file "$next_query" "" "" "$file"; then
            log "" "$(echo-skip)"
        else
            log "" "$(echo-progress solve)"
            csv_line="$file,"
            command_succeeded=
            success=
            extracted_data=

            # after a certain number of successive attempts without a parsed result, skip any further attempts
            # this is useful if files are executed in order of increasingly complexity, as later files will likely not be solvable either
            # if files naturally cluster into several groups of increasing complexity (like Linux's architectures), we can optionally group them accordingly
            if [[ -n $attempt_grouper ]]; then
                attempt_file=$(output-file "$("$attempt_grouper" "$file" "$next_query").attempts")
            else
                attempt_file=$(output-file "default.attempts")
            fi
            failed_attempts=$(count-lines-atomically "$attempt_file")
            if [[ -n $attempts ]] && [[ $failed_attempts -ge $attempts ]]; then
                fail_fast=y
            fi

            # attempt to solve the file with the solver
            if [[ -z $fail_fast ]]; then
                # shellcheck disable=SC2046
                measure "$timeout" $("$solver" "$output") | tee "$output_log"
            fi

            # check whether the solving attempt was successful
            if [[ -z $fail_fast ]] \
                && { [[ -n $ignore_exit_code ]] || [[ $(grep -oP "^measure_exit_code=\K.*" < "$output_log") -eq 0 ]]; } \
                && ! grep -q "^measure_timeout=y" < "$output_log"; then
                command_succeeded=y
            fi
            
            # collect results into CSV line
            csv_line+="$solver_name,$next_query,$(grep -oP "^measure_time=\K.*" < "$output_log" || echo)"

            # collect additional data fields (e.g., satisfiability or model count) if requested and if solving succeeded
            if [[ -n $data_extractor ]]; then
                if [[ -n $command_succeeded ]]; then
                    extracted_data=$("$data_extractor" "$output_log")
                    csv_line+=",$extracted_data"
                    # a solver process that exits before the timeout but produces no parsable
                    # result (for example after an OOM kill) is still a failed attempt
                    if [[ -n $extracted_data ]] && [[ ,$extracted_data, != *,NA,* ]]; then
                        success=y
                    fi
                else
                    for _ in $(seq 1 $(($(echo "$data_fields" | tr -cd , | wc -c)+1))); do
                        csv_line+=",NA"
                    done
                fi
            elif [[ -n $command_succeeded ]]; then
                success=y
            fi

            # update the consecutive-failure state only for actual invocations, a parsed result resets the group
            if [[ -z $fail_fast ]]; then
                if [[ -n $success ]]; then
                    clear-atomically "$attempt_file"
                else
                    append-atomically "$attempt_file" "$file"
                fi
            fi

            # clean up and append results to CSV file
            rm-safe "$output_log"
            append-atomically "$(output-csv)" "$csv_line"

            # report success or failure
            if [[ -n $success ]]; then
                log "" "$(echo-done)"
            else
                log "" "$(echo-fail)"
            fi
        fi

        # advance iterator to next query
        next_query=$("$query_iterator" "$file" "$input" "$input_extension" "$output" "$state")
    done

    # clean up redundant state files
    rm-safe "$output" "$state"
}

# solves one already ordered group sequentially to ensure that consecutive attempts are tracked correctly
solve-file-group(file_list, input_extension, solver_name, solver, data_fields=, data_extractor=, timeout=0, ignore_exit_code=, attempts=, attempt_grouper=, query_iterator=) {
    local file
    while IFS= read -r file; do
        solve-file "$file" "$input_extension" "$solver_name" "$solver" "$data_fields" "$data_extractor" "$timeout" "$ignore_exit_code" "$attempts" "$attempt_grouper" "$query_iterator"
    done < "$file_list"
}

# lists solver inputs in filename order by default, or by a numeric CSV field when requested
solve-input-files(csv_file, input_extension, order_field=) {
    if [[ -z $order_field ]]; then
        table-field "$csv_file" "${input_extension}_file" | grep -v NA$ | sort -V
        return
    fi
    paste \
        <(table-field "$csv_file" "$order_field") \
        <(table-field "$csv_file" "${input_extension}_file") \
        | awk -F '\t' '$2 !~ /NA$/ { print }' \
        | sort -s -t $'\t' -k1,1n -k2,2V \
        | cut -f2
}

# solves a list of files
solve-files(csv_file, input_extension, solver_name, solver, data_fields=, data_extractor=, timeout=0, jobs=1, ignore_exit_code=, attempts=, attempt_grouper=, query_iterator=, order_field=) {
    if [[ ! -f $(output-csv) ]]; then
        echo -n "${input_extension}_file,${input_extension}_solver,${input_extension}_query,${input_extension}_solver_time" > "$(output-csv)"
        if [[ -n $data_fields ]]; then
            echo ",${data_fields//-/_}" >> "$(output-csv)"
        else
            echo >> "$(output-csv)"
        fi
    fi
    # exact consecutive-attempt tracking requires sequential execution within a group (e.g., all systems for an extractor)
    if [[ $jobs -gt 1 ]] && [[ -n $attempts ]] && [[ -n $attempt_grouper ]]; then
        source-lambda "$attempt_grouper"
        local group_directory group group_file group_index=0 file
        local -A group_files=()
        group_directory=$(mktemp -d)
        while IFS= read -r file; do
            group=$("$attempt_grouper" "$file" "")
            if [[ -z ${group_files[$group]+x} ]]; then
                group_file="$group_directory/$group_index"
                group_files[$group]=$group_file
                group_index=$((group_index + 1))
            fi
            echo "$file" >> "${group_files[$group]}"
        done < <(solve-input-files "$csv_file" "$input_extension" "$order_field")
        find "$group_directory" -type f | sort -V \
            | parallel -q ${jobs:+"-j$jobs"} "$SRC_DIRECTORY/main.sh" \
            solve-file-group "{}" "$input_extension" "$solver_name" "$solver" "$data_fields" "$data_extractor" "$timeout" "$ignore_exit_code" "$attempts" "$attempt_grouper" "$query_iterator"
        rm-safe "$group_directory"
    elif [[ $jobs -eq 1 ]] || [[ -n $attempts ]]; then
        while IFS= read -r file; do
            solve-file "$file" "$input_extension" "$solver_name" "$solver" "$data_fields" "$data_extractor" "$timeout" "$ignore_exit_code" "$attempts" "$attempt_grouper" "$query_iterator"
        done < <(solve-input-files "$csv_file" "$input_extension" "$order_field")
    else  
        solve-input-files "$csv_file" "$input_extension" "$order_field" \
            | parallel -q ${jobs:+"-j$jobs"} "$SRC_DIRECTORY/main.sh" \
            solve-file "{}" "$input_extension" "$solver_name" "$solver" "$data_fields" "$data_extractor" "$timeout" "$ignore_exit_code" "$attempts" "$attempt_grouper" "$query_iterator"
    fi
    # once all workers have finished, empty attempt files can safely be removed
    for attempt_file in "$(output-directory)"/"$OUTPUT_FILE_PREFIX".*.attempts; do
        [[ -e $attempt_file ]] && rm-if-empty "$attempt_file"
    done
}

# runs a solver on a file
solve(solver, kind=, parser=, input_extension=dimacs, timeout=0, jobs=1, attempts=, attempt_grouper=, query_iterator=, order_field=) {
    parser=${parser:-$kind}
    solve-files \
        "$(input-csv)" \
        "$input_extension" \
        "$solver" \
        "$(lambda input 'echo '"$solver"' "$input"')" \
        "$kind" \
        "$(lambda output_log 'parse-result-'"$parser"' "$output_log"')" \
        "$timeout" \
        "$jobs" \
        y \
        "$attempts" \
        "$attempt_grouper" \
        "$query_iterator" \
        "$order_field"
}

# creates one shared attempt history and sequential job per extractor and system
system-attempt-grouper(file, query=) {
    local system_directory
    system_directory=$(dirname "$file")
    echo "$(basename "$(dirname "$system_directory")").$(basename "$system_directory")"
}

# performs a single solver call on the given input file
# this corresponds to void analysis for SAT solvers, and feature-model cardinality for #SAT solvers
query-void(file, input, input_extension, output, state) {
    if [[ ! -f "$state" ]]; then
        touch "$state"
        cp "$input" "$output"
        echo void
    fi
}

# performs a complex solver query, where arbitrary unit-clause assumptions are allowed
# polarities is a comma-separated string of '+' and '-' characters indicating the state of the corresponding feature
query-complex(kind, polarities, features_extension, file, input, input_extension, output, state) {
    local feature
    if [[ ! -f "$state" ]]; then
        # try to locate the features file to be queried for the current input file
        # by default, we assume the query sample stage stores it under the same directory structure as the input file
        local features_file_base features_file
        features_file_base="$DOCKER_INPUT_DIRECTORY/$QUERY_SAMPLE_INPUT_KEY"
        features_file="$(dirname "$file")/$(basename "$file" ".$input_extension").$features_extension"
        # however, possibly the query sample stage is less specifically aggregated, so we remove the first directory component and try again
        while [[ ! -f "$features_file_base/$features_file" && "$features_file" == */* ]]; do
            features_file="${features_file#*/}"
        done
        if [[ ! -f "$features_file_base/$features_file" ]]; then
            error "Could not locate corresponding features file in the query sample for a complex query on file '$file'."
        fi
        cp "$features_file_base/$features_file" "$state"
    fi
    features=$(head -n1 "$state")
    if [[ -z $features ]]; then
        return
    fi
    sed -i '1d' "$state"
    cp "$input" "$output"
    to-array features
    to-array polarities
    echo -n "$kind"
    for i in "${!features[@]}"; do
        feature="${features[$i]}"
        polarity="${polarities[$i]}"
        echo -n " $polarity$feature"
        dimacs-assume "$output" "$feature" "${polarity/+/}"
    done
    echo
}

# queries the solver regarding whether the given partial configuration is valid
# this is meant to be used together with compute-random-sample(...) and --t-wise > 1
query-partial(polarities, features_extension, file, input, input_extension, output, state) {
    query-complex partial "$polarities" "$features_extension" "$file" "$input" "$input_extension" "$output" "$state"
}

# queries the solver regarding whether the given features are core
query-core(features_extension, file, input, input_extension, output, state) {
    query-complex core - "$features_extension" "$file" "$input" "$input_extension" "$output" "$state"
}

# queries the solver regarding whether the given features are dead
query-dead(features_extension, file, input, input_extension, output, state) {
    query-complex dead + "$features_extension" "$file" "$input" "$input_extension" "$output" "$state"
}

# parses results of typical satisfiability solvers
parse-result-sat(output_log) {
    if grep -q "^s SATISFIABLE\|^SATISFIABLE" "$output_log"; then
        echo true
    elif grep -q "^s UNSATISFIABLE\|^UNSATISFIABLE" "$output_log"; then
        echo false
    else
        echo NA
    fi
}

# parses results of various #SAT solvers
parse-result-sharp-sat(output_log) {
    local model_count
    model_count=$(sed -z 's/\n# solutions \n/SHARPSAT/g' < "$output_log" \
        | grep -oP "((?<=Counting...)\d+(?= models)|(?<=  Counting... )\d+(?= models)|(?<=c model count\.{12}: )\d+|(?<=^s )\d+|(?<=^s mc )\d+|(?<=#SAT \(full\):   		)\d+|(?<=SHARPSAT)\d+|(?<=Number of solutions\t\t\t)[.e+\-\d]+)" || true)
    echo "${model_count:-NA}"
}

# parses results of #SAT solvers that use the format of the model-counting competition 2022
parse-result-sharp-sat-mcc22(output_log) {
    model_count_int=$(grep "^c s exact .* int" < "$output_log" | cut -d' ' -f6)
    model_count_double=$(grep "^c s exact double prec-sci" < "$output_log" | cut -d' ' -f6)
    model_count_log10=$(grep "^c s log10-estimate" < "$output_log" | cut -d' ' -f4)
    echo "${model_count_int:-NA}"
}

# runs a Jupyter notebook and stores its results and named figures in the stage output
run-jupyter-notebook(payload_file, to=html, options=) {
    export PYDEVD_DISABLE_FILE_VALIDATION=1
    export DOCKER_SRC_DIRECTORY
    export FIGURES="$(output-directory)/figures"
    export PLOTLY_RENDERER=notebook
    jupyter nbconvert --to "$to" ${options:+"$options"} --execute --output-dir "$(output-directory)" "$SRC_EXPERIMENT_DIRECTORY/$payload_file"
}

# expresses the intent to mount the default input in DIMACS solving stages
# can be passed as --input to solve(...)
mount-dimacs-input(input=transform-to-dimacs) {
    echo "$MAIN_INPUT_KEY=$input"
}

# expresses the intent to mount a query sample in solving stages
# can be passed as --input to solve(...)
mount-query-sample(input) {
    echo "$QUERY_SAMPLE_INPUT_KEY=$input"
}

# denote the intent to clone SAT heritage solvers in the experiment
add-sat-heritage() {
    add-hook-step post-experiment-systems-hook post-experiment-systems-hook-sat-heritage
}

# clone additional SAT heritage solvers, so they can be used in solving stages
post-experiment-systems-hook-sat-heritage() {
    add-system --system "$SAT_HERITAGE_SYSTEM_NAME" --url "$SAT_HERITAGE_URL"
}

# expresses the intent to mount SAT heritage solvers in solving stages
# can be passed as --input to solve(...)
# assumes that SAT heritage was cloned before using add-sat-heritage
mount-sat-heritage(input=clone-systems) {
    echo "$SAT_HERITAGE_INPUT_KEY=$input"
}

# selects a solver from SAT heritage to be run inside a solving stage
# can be used inside the --solver_specs of solve(...)
solve-sat-heritage(solver) {
    echo "$DOCKER_INPUT_DIRECTORY/$SAT_HERITAGE_INPUT_KEY/$SAT_HERITAGE_SYSTEM_NAME/run.sh $solver"
}

# expresses the intent to mount files and their pairs stages in diff stages
# can be passed as --input to diff-with-clausy(...)
mount-for-diff(input=extract-kconfig-models, pair_input=compute-file-pairs, variable_map_input=) {
    local mounts="$MAIN_INPUT_KEY=$input,$PAIR_INPUT_KEY=$pair_input"
    [[ -n $variable_map_input ]] && mounts+=",$VARIABLE_MAP_INPUT_KEY=$variable_map_input"
    echo "$mounts"
}

# diffs pairs of feature model files using clausy
# evaluate_diff.sh provides the CSV header, timing, and multi-row output
diff-with-clausy(file_field, timeout=0, attempts=, group_field=, variable_map_field=, jobs=1) {
    assert-command parallel flock
    local pair_csv
    pair_csv="$(input-csv "$PAIR_INPUT_KEY")"
    if ! [[ -s $(output-csv) ]]; then
        scripts/evaluate_diff.sh --header-only > "$(output-csv)"
    fi
    # a shared attempt history must remain sequential when no grouping field is given
    if [[ $jobs -eq 1 ]] || [[ -z $group_field ]]; then
        diff-file-pairs \
            --pair-csv "$pair_csv" \
            --file-field "$file_field" \
            --timeout "$timeout" \
            --attempts "$attempts" \
            --group-field "$group_field" \
            --variable-map-field "$variable_map_field"
        return
    fi

    # preserve pair order within each independent attempt history
    local group_directory group_index parallel_status=0
    group_directory=$(mktemp -d)
    group_index=$(table-field-index "$pair_csv" "$group_field")
    # keep the awk if brace on its own line so the bash preprocessor leaves it alone
    awk -F, -v directory="$group_directory" -v field="$group_index" '
        NR == 1 { header = $0; next }
        {
            group = $field
            if (!(group in files))
            {
                files[group] = directory "/" count++ ".csv"
                print header > files[group]
                close(files[group])
            }
            print >> files[group]
            close(files[group])
        }
    ' "$pair_csv"
    find "$group_directory" -type f | sort -V \
        | parallel -q -j "$jobs" "$SRC_DIRECTORY/main.sh" \
        diff-file-pairs --pair-csv "{}" --file-field "$file_field" \
        --timeout "$timeout" --attempts "$attempts" --group-field "$group_field" \
        --variable-map-field "$variable_map_field" || parallel_status=$?
    rm-safe "$group_directory"
    return "$parallel_status"
}

# iterates over ordered pairs, calling evaluate_diff.sh for each pair
# evaluate_diff.sh manages timing and multi-row output for each pair
# if attempts is set and that many consecutive pairs in a group all timed out, skip remaining pairs in that group
diff-file-pairs(pair_csv, file_field, timeout=0, attempts=, group_field=, variable_map_field=) {
    local left_field="left_${file_field}"
    local right_field="right_${file_field}"
    local left_files right_files group_values=() variable_map_files=()
    readarray -t left_files < <(table-field "$pair_csv" "$left_field")
    readarray -t right_files < <(table-field "$pair_csv" "$right_field")
    if [[ -n $variable_map_field ]]; then
        readarray -t variable_map_files < <(table-field "$pair_csv" "$variable_map_field")
    fi
    if [[ -n $attempts ]] && [[ -n $group_field ]]; then
        readarray -t group_values < <(table-field "$pair_csv" "$group_field")
    fi
    for ((i=0; i<${#left_files[@]}; i++)); do
        local left_file="${left_files[$i]}"
        local right_file="${right_files[$i]}"
        if [[ $left_file == NA ]] || [[ $right_file == NA ]]; then
            continue
        fi
        local left_path right_path variable_map_path=
        left_path="$(input-directory)/$left_file"
        right_path="$(input-directory)/$right_file"
        if [[ -n $variable_map_field ]]; then
            variable_map_path="$DOCKER_INPUT_DIRECTORY/$VARIABLE_MAP_INPUT_KEY/${variable_map_files[$i]}"
        fi
        log "$(dirname "$left_file")/{$(basename "$left_file"),$(basename "$right_file")}"
        if [[ -f $(output-csv) ]] && grep -qP "^\Q$left_file,$right_file,\E" "$(output-csv)"; then
            log "" "$(echo-skip)"
            continue
        fi
        if is-file-empty "$left_path" || is-file-empty "$right_path"; then
            log "" "$(echo-fail)"
            continue
        fi

        # determine whether consecutive timeouts in this group have reached the attempts limit
        local timeout_file='' dry_run=''
        if [[ -n $attempts ]]; then
            if [[ -n $group_field ]]; then
                timeout_file=$(output-file "${group_values[$i]/\//_}.timeout")
            else
                timeout_file=$(output-file "default.timeout")
            fi
            local timeouts
            timeouts="$(wc -l 2>/dev/null < "$timeout_file" || echo 0)"
            if [[ $timeouts -ge $attempts ]]; then
                log "" "$(echo-skip)"
                dry_run=y
            fi
        fi
        if [[ -z $dry_run ]]; then
            log "" "$(echo-progress diff)"
        fi

        local tmp_csv csv_rows
        tmp_csv=$(mktemp)
        [[ -z $variable_map_path || -f $variable_map_path ]] \
            || error "Variable map not found: $variable_map_path"
        DRY_RUN=$dry_run \
            VARIABLE_MAP="$variable_map_path" \
            scripts/evaluate_diff.sh "$left_path" "$right_path" "$tmp_csv" "$timeout" kissat \
            >> "$(output-log)"

        # detect whether all (or all but one) diff runs for this pair timed out
        # the reason why we allow one time out is that the run "false,false,satisfy,kissat,tseitin"
        # almost always succeeds (yielding an undescriptive arbitrary edit) because it contains no time-intensive operation
        # so, having at least two successes means some time-intensive operation succeeded (counting or slicing or simplified reasoning)
        # this cuts down the experiment duration considerably
        # also, if there is only one success, there is nothing to compare to, which justifies skipping the pair as well
        # when interpreting the results, be careful that there could be one successful kissat run that is now documented as a timeout in the CSV
        # this run should probably be excluded in the data analysis stage
        local pair_timed_out=
        if [[ -n $attempts ]] && [[ -z $dry_run ]]; then
            local nonempty_count
            nonempty_count=$(table-field "$tmp_csv" "classification" | grep -c . || true)
            if [[ $nonempty_count -le 1 ]]; then
                pair_timed_out=y
            fi
        fi

        # append all rows for a pair under one lock
        csv_rows=$(tail -n +2 "$tmp_csv" | sed "s|$(input-directory)/||g")
        if [[ -n $csv_rows ]]; then
            append-atomically "$(output-csv)" "$csv_rows"
        fi
        rm-safe "$tmp_csv"

        if [[ -z $dry_run ]]; then
            if grep -qP "^\Q$left_file,$right_file,\E" "$(output-csv)" 2>/dev/null; then
                log "" "$(echo-done)"
                if [[ -n $attempts ]]; then
                    if [[ -n $pair_timed_out ]]; then
                        append-atomically "$timeout_file" "$left_file,$right_file"
                    else
                        rm-safe "$timeout_file"
                    fi
                fi
            else
                log "" "$(echo-fail)"
            fi
        fi
    done
}
