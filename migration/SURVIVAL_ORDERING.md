# Phase 4 Immortal Essence

The dated [Arik level-20 sheet](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04) marks Immortal Essence live. Once per day, the first damage that would leave Arik at 0 HP or below leaves him at 1 HP instead. It is automatic and takes no action.

The base sheet now owns a sourced `essence` pool with a `day` cadence and names it as `survival_pool`. The pit no longer injects an unsourced carrier-only copy. The generic survival resolver consumes the pool immediately after the damage packet, records the prevented endpoint and source receipt, and sets HP to 1. A second lethal packet in the same carried resource state defeats him normally. External resource-state export already preserves depleted daily balances between encounters; no combat turn or round restores the pool.

The same dated source states that Immortal Essence resolves before Death Throes: keeping Arik above 0 prevents the latter trigger. The current resolver already performs survival before its post-damage defeated/critical branch. Death Throes itself is not added here. Its trigger, radius, split damage and once-per-day limit are recorded, but the source leaves its save DC to the GM when it matters. No DC, burst target set or campaign use is inferred.

The controlled base-card test proves the first and second lethal packets and checks the source receipt in the live event. The measured Phase 4 pit regression now gives Arik 164 wins and Rilvyr 86 on seeds 5000–5249; Immortal Essence fired 125 times. That is a scoped correction after adding a sourced omitted feature, not a certified win rate or a campaign outcome.
