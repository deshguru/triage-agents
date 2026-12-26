# Debug workflow runs

Workflows › Builder

Use the debugger to go through a workflow step by step, look at the values it uses, and find out why
a step didn't run.

## Set a breakpoint

1. Open the workflow in the builder.
2. Right-click a step and select **Toggle breakpoint**. A red dot marks the breakpoint.
3. Click **Test** > **Run with debugger**.

When the run reaches the breakpoint, it pauses and the builder highlights the step.

## Go through a run

- **Next step**: run the current step and pause at the one after it.
- **Step into**: open a sub-workflow and pause at its first step.
- **Step out**: finish the sub-workflow and go back to the main one.

## Look at values

While a run is paused, point to a connection to see the data that went through it. To follow a value
for the whole run, add it to the **Watch** panel.

## Replay a finished run

The run history keeps every step with its time and values. Open a failed run and click **Replay** to
go through it again without running the workflow.

## Related topics

- Test workflows
- View run history
- Use variables
