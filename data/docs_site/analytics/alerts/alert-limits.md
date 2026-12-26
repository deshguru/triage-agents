# Alert limits

Analytics › Alerts

Alert limits stop a noisy metric from flooding a channel. When a limit is reached, further alerts
are held and sent together as one summary.

## Set a limit

1. In the left menu, click **Alerts** > **Channels**.
2. Select an email, chat, or webhook channel.
3. In the **Daily limit** field, enter the largest number of alerts to send per day.
4. Click **Save**.

## Example

A daily limit of 200 on an email channel sends the first 200 alerts as they happen. The rest
arrive in a summary at midnight, in the workspace time zone.

## Related topics

- Create alerts
- Alert thresholds
- Mute alerts
