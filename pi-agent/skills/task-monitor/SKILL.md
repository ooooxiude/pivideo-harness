---
name: task-monitor
description: Inspect video transcription and analysis task status using read-only MCP tools.
---

# Task Monitor

## Purpose

Inspect the current authorized video's processing state
without starting new analysis or transcription tasks.

## Available Tools

get_video_metadata:
Retrieve the current video's metadata and processing status.

get_transcription_status:
Retrieve the current video's transcription task status.

get_analysis_status:
Retrieve an existing analysis task status using its exact
goal and mode.

## Workflow

1. Identify whether the user asks about transcription,
   video processing, or an existing analysis task.
2. Select the appropriate status tool.
3. Read the current task state.
4. Explain the observed state in plain Chinese.
5. Distinguish confirmed facts from possible causes.
6. Provide appropriate troubleshooting suggestions.

## Constraints

- Only access the current authorized video.
- Never invent task states or progress values.
- Do not start, retry, cancel or delete tasks.
- Do not repeatedly poll the same task in one request.
- Do not perform semantic search for status-only questions.
- Do not treat task status or metadata as ASR/OCR evidence.
- Do not guess an existing analysis task's goal or mode.
- Never expose internal credentials or database keys.