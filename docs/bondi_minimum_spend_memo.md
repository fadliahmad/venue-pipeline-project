# Bondi Terrace: did the minimum-spend increase pay off?

**To:** Bondi Terrace manager · **From:** ClubTech data team · **Data to:** 16 November 2026

**Short answer: partly.** Revenue is up, but booking numbers have stalled while other venues grew.
We compared visits in the 4 weeks after 20 October with the 4 weeks before.

| | 22 Sep – 19 Oct | 20 Oct – 16 Nov | Change |
| --- | ---: | ---: | ---: |
| Bookings | 446 | 451 | +1% |
| Average booking value | AUD 481 | AUD 550 | +14% |
| No-show rate (of visits due) | 13.5% | 6.0% | −7.5 pts |
| Cancellation rate | 9.0% | 14.6% | +5.6 pts |
| Revenue (paid, net of refunds) | AUD 186,970 | AUD 208,151 | +11% |

- **Spend per booking rose by the full 20%.** Guests who booked after the change average AUD 579. The
  overall average shows only 14% because 42% of recent visits were booked earlier, at the old minimum.
- **No-shows halved.** Other ClubTech venues also had fewer no-shows, but by 2.5 points at most, so most of
  your drop, but not all, looks like the higher commitment working.
- **Cancellations rose**, to 22% and 18% of bookings in the first two weeks of November.
- **Bookings were flat.** Our other five venues grew 6–39% over the same weeks.

**How sure are we?** The changes in spend, no-shows and cancellations are too large to be chance.
Whether the increase *caused* them is less certain: four weeks is short, early summer changes demand,
and we have no other Sydney venue to compare with. Flat bookings while others grew is the main warning
sign, not proof.

**Recommendation:** keep the new minimum spend, and review it again in mid-December with a full
summer month of data. Until then, watch weekly bookings and cancellations, and ask guests who cancel
why. If bookings are still flat while cancellations stay high, a smaller increase may earn more.

*Code: [dbt/analyses/bondi_minimum_spend_before_after.sql](../dbt/analyses/bondi_minimum_spend_before_after.sql),
[bondi_minimum_spend_weekly.sql](../dbt/analyses/bondi_minimum_spend_weekly.sql).*
