//::///////////////////////////////////////////////
//:: True Necomancer Energy Drain
//:: PRC_TN_EnDrain.nss
//:://////////////////////////////////////////////
/*
    Target loses 2d4 levels.
    Undead gain 2d4x5 HP for one hour.
*/
//:://////////////////////////////////////////////
//:: Created By: Stratovarius
//:: Created On: Mar 4, 2004
//:://////////////////////////////////////////////

#include "prc_inc_template"

void main()
{
    DoRacialSLA(SPELL_ENERGY_DRAIN);
}


