# Configure dataset refresh

Data Platform › Datasets

Refresh settings control when a dataset loads new data from its source. The right setting balances
fresh data against the cost of reading from the source system.

## Refresh options

| Option | When the dataset refreshes |
|---|---|
| **Once per session** | At the start of each user session (personal datasets only). |
| **If older than** | When someone opens the dataset and its age is greater than the interval you set. |
| **Never while** | Not at all, as long as the condition you enter is true. |
| **Refresh condition** | When someone opens the dataset and the condition is true. |

## Set the refresh option

1. In the workspace, open the dataset.
2. On the **Loading** tab, in the **Refresh** section, select an option.
3. For **If older than**, enter the interval in days, hours, and minutes.
4. For **Refresh condition**, select a condition or create one.
5. Click **Save**.

## Combining options

You can set an interval and a refresh condition on the same dataset. In that case the dataset
refreshes when either one says it should.

## Things to consider

- Shared datasets refresh for everyone. Frequent refreshes affect every user of the workspace.
- A dataset with parameters keeps one copy per parameter value, and each copy ages on its own.

## Related topics

- Dataset scope
- Dataset sources
- Troubleshoot datasets
