#!/usr/bin/env nextflow
nextflow.enable.dsl=2

// Each process refers to the same durable run directory on a shared filesystem.
// The Python worker checks existing outputs before reusing them, even on resume.
def quoted(value) {
    return "'" + value.toString().replace("'", "'\"'\"'") + "'"
}

process PREPARE {
    label 'dc_prepare'
    cache false
    input:
    val settings
    val root
    output:
    path 'jobs.txt'
    script:
    """
    set -euo pipefail
    export PYTHONPATH=${quoted(projectDir)}:"\${PYTHONPATH:-}"
    python3 -m designchord prepare --config ${quoted(settings)} --out ${quoted(root)}
    cp ${quoted(root + '/jobs.txt')} jobs.txt
    """
}

process FEATURES {
    tag "$job"
    label 'dc_features'
    cache false
    input:
    tuple val(root), val(job)
    output:
    tuple val(root), val(job)
    script:
    """
    set -euo pipefail
    export PYTHONPATH=${quoted(projectDir)}:"\${PYTHONPATH:-}"
    python3 -m designchord worker --stage features --out ${quoted(root)} --job ${quoted(job)} ${params.retry ? '--retry' : ''}
    """
}

process INFERENCE {
    tag "$job"
    label 'dc_inference'
    cache false
    input:
    tuple val(root), val(job)
    output:
    val job
    script:
    """
    set -euo pipefail
    export PYTHONPATH=${quoted(projectDir)}:"\${PYTHONPATH:-}"
    python3 -m designchord worker --stage inference --out ${quoted(root)} --job ${quoted(job)} ${params.retry ? '--retry' : ''}
    """
}

process REPORT {
    label 'dc_report'
    cache false
    input:
    val root
    val done
    output:
    stdout
    script:
    """
    set -euo pipefail
    export PYTHONPATH=${quoted(projectDir)}:"\${PYTHONPATH:-}"
    python3 -m designchord collect --out ${quoted(root)}
    """
}

workflow {
    if (!params.out) error('Provide --out RUN_DIRECTORY and optionally --settings CONFIG.json')
    def root = file(params.out).toAbsolutePath().normalize().toString()
    if (params.settings) {
        def settings = file(params.settings, checkIfExists: true).toAbsolutePath().toString()
        jobs = PREPARE(settings, root)
    } else {
        jobs = Channel.fromPath(root + '/jobs.txt', checkIfExists: true)
    }
    work_items = jobs.splitText().map { line -> tuple(root, line.trim()) }
    FEATURES(work_items)
    INFERENCE(FEATURES.out)
    REPORT(root, INFERENCE.out.toList())
    REPORT.out.view()
}
