//::///////////////////////////////////////////////
//:: Ring of Virtuous Good
//:: prc_itmrng_vgood
//::///////////////////////////////////////////////
/*
    Equip (good/neutral):  Permanent, undispellable
                           mind-spell immunity and SR 25
                           vs evil + on-hit blindness
                           vs evil attackers via skin.
    Equip (evil):          Permanent, undispellable
                           negative level.
    Unequip:               Both effects removed.
 
    Note: +4 deflection AC and +4 resistance saves
    are handled as itemprops in craft_ring.2da.
 
    Registered via PRC8 event hook system —
    works for PCs and NPCs alike.
*/
//::///////////////////////////////////////////////
#include "prc_inc_spells"  
#include "prc_inc_skin"  
#include "inc_eventhook"  
#include "prc_inc_function"
 
const string RING_HOLY_AURA_TAG     = "PRC_RING_HOLY_AURA";
const string RING_HOLY_AURA_NL      = "PRC_RING_HOLY_AURA_NL";
const string RING_HOLY_AURA_ONHIT   = "PRC_RING_HOLY_AURA_OH";
const string RING_VIRTUOUS_GOOD_TAG = "PRC_ITMRNG_VGOOD";
const string RING_AURA_ARMOR 		= "PRC_RING_AURA_ARMOR";
 
// -------------------------------------------------------------------
// On-hit blindness handler — routed via PRC event system
// -------------------------------------------------------------------
void OnHitHolyAura(object oPC)    
{    
    object oItem = GetSpellCastItem();    
    object oAttacker = PRCGetSpellTargetObject();    
      
    // If oPC is actually the item (from EVENT_ITEM_ONHIT), get the real PC  
    if(GetBaseItemType(oPC) == BASE_ITEM_ARMOR ||   
       GetBaseItemType(oPC) == BASE_ITEM_CREATUREITEM)  
    {  
        oPC = GetItemPossessor(oPC);  
    }  
        
    if(DEBUG) DoDebug("prc_itmrng_vgood: OnHitHolyAura called\n"    
                    + "oPC = " + DebugObject2Str(oPC) + "\n"    
                    + "oItem = " + DebugObject2Str(oItem) + "\n"    
                    + "oAttacker = " + DebugObject2Str(oAttacker) + "\n"    
                    + "ItemType = " + IntToString(GetBaseItemType(oItem)) + "\n"    
                      );    
        
    // Check for armor or creature skin    
    if(GetBaseItemType(oItem) != BASE_ITEM_ARMOR &&    
       GetBaseItemType(oItem) != BASE_ITEM_CREATUREITEM)    
    {    
        if(DEBUG) DoDebug("prc_itmrng_vgood: Not from armor or skin, returning");    
        return;    
    }    
        
    if (!GetIsObjectValid(oAttacker))    
    {    
        if(DEBUG) DoDebug("prc_itmrng_vgood: Invalid attacker, returning");    
        return;    
    }    
        
    if (GetAlignmentGoodEvil(oAttacker) != ALIGNMENT_EVIL)    
    {    
        if(DEBUG) DoDebug("prc_itmrng_vgood: Attacker not evil, returning");    
        return;    
    }    
    
    int nDC = 10 + 8 + GetAbilityModifier(ABILITY_WISDOM, oPC);    
    if(DEBUG) DoDebug("prc_itmrng_vgood: DC = " + IntToString(nDC));    
    
    if (!PRCMySavingThrow(SAVING_THROW_FORT, oAttacker, nDC,    
            SAVING_THROW_TYPE_SPELL, oPC))    
    {    
        if(DEBUG) DoDebug("prc_itmrng_vgood: Save failed, applying blindness");    
        effect eBlind = SupernaturalEffect(EffectBlindness());    
        ApplyEffectToObject(DURATION_TYPE_PERMANENT, eBlind, oAttacker);    
        ApplyEffectToObject(DURATION_TYPE_INSTANT,    
            EffectVisualEffect(VFX_IMP_BLIND_DEAF_M), oAttacker);    
    }    
    else    
    {    
        if(DEBUG) DoDebug("prc_itmrng_vgood: Save succeeded");    
    }    
}
 
// -------------------------------------------------------------------
// Skin on-hit property management
// -------------------------------------------------------------------
void RemoveOnHitPropFromItem(object oItem)
{
    itemproperty ip = GetFirstItemProperty(oItem);
    while(GetIsItemPropertyValid(ip))
    {
        if(GetItemPropertyTag(ip) == RING_HOLY_AURA_ONHIT)
            RemoveItemProperty(oItem, ip);
        ip = GetNextItemProperty(oItem);
    }
}
 
 
 
void AddOnHitToSkin(object oPC)
{
    object oSkin  = GetPCSkin(oPC);
    object oArmor = GetLocalObject(oPC, RING_AURA_ARMOR);
 
    itemproperty ip = ItemPropertyOnHitCastSpell(
        IP_CONST_ONHIT_CASTSPELL_ONHIT_UNIQUEPOWER, 1);
    ip = TagItemProperty(ip, RING_HOLY_AURA_ONHIT);
 
    if(GetIsObjectValid(oArmor))
    {
        RemoveOnHitPropFromItem(oArmor);
        IPSafeAddItemProperty(oArmor, ip, 9999.0f, X2_IP_ADDPROP_POLICY_KEEP_EXISTING);
        AddEventScript(oArmor, EVENT_ITEM_ONHIT, "prc_itmrng_vgood", TRUE, FALSE);
    }
    else
    {
        RemoveOnHitPropFromItem(oSkin);
        IPSafeAddItemProperty(oSkin, ip, 0.0, X2_IP_ADDPROP_POLICY_KEEP_EXISTING);
        AddEventScript(oPC, EVENT_ONHIT, "prc_itmrng_vgood", TRUE, FALSE);
    }
 
    SetLocalString(oPC, RING_HOLY_AURA_ONHIT, "prc_itmrng_vgood");
 
    if(DEBUG) DoDebug("prc_itmrng_vgood: Added on-hit to armor/skin and hooked event");
}


void RemoveOnHitFromSkin(object oPC)
{
    object oArmor = GetLocalObject(oPC, RING_AURA_ARMOR);
    if(GetIsObjectValid(oArmor))
    {
        RemoveEventScript(oArmor, EVENT_ITEM_ONHIT, "prc_itmrng_vgood", TRUE, FALSE);
        RemoveOnHitPropFromItem(oArmor);
    }
    else
    {
        RemoveEventScript(oPC, EVENT_ONHIT, "prc_itmrng_vgood", TRUE, FALSE);
        RemoveOnHitPropFromItem(GetPCSkin(oPC));
    }
 
    DeleteLocalObject(oPC, RING_AURA_ARMOR);
    DeleteLocalString(oPC, RING_HOLY_AURA_ONHIT);
}

void OnArmorEquip()  
{  
    object oPC   = GetPCItemLastEquippedBy();  
    object oItem = GetPCItemLastEquipped();  
   
    if(GetLocalString(oPC, RING_HOLY_AURA_ONHIT) != "prc_itmrng_vgood") return;  
    if(GetBaseItemType(oItem) != BASE_ITEM_ARMOR) return;  
   
    object oOldArmor = GetLocalObject(oPC, RING_AURA_ARMOR);  
    if(GetIsObjectValid(oOldArmor))  
    {  
        RemoveOnHitPropFromItem(oOldArmor);  
        RemoveEventScript(oOldArmor, EVENT_ITEM_ONHIT, "prc_itmrng_vgood", TRUE, FALSE);  
    }  
    else  
    {  
        RemoveOnHitPropFromItem(GetPCSkin(oPC));  
        RemoveEventScript(oPC, EVENT_ONHIT, "prc_itmrng_vgood", TRUE, FALSE);  
    }  
   
    itemproperty ip = ItemPropertyOnHitCastSpell(  
        IP_CONST_ONHIT_CASTSPELL_ONHIT_UNIQUEPOWER, 1);  
    ip = TagItemProperty(ip, RING_HOLY_AURA_ONHIT);  
    IPSafeAddItemProperty(oItem, ip, 9999.0f, X2_IP_ADDPROP_POLICY_KEEP_EXISTING);  
    AddEventScript(oItem, EVENT_ITEM_ONHIT, "prc_itmrng_vgood", TRUE, FALSE);  
    SetLocalObject(oPC, RING_AURA_ARMOR, oItem);  
   
    if(DEBUG) DoDebug("prc_itmrng_vgood: Moved on-hit to newly equipped armor");  
}
 
void OnArmorUnequip()  
{  
    object oPC   = GetPCItemLastUnequippedBy();  
    object oItem = GetPCItemLastUnequipped();  
   
    if(GetLocalString(oPC, RING_HOLY_AURA_ONHIT) != "prc_itmrng_vgood") return;  
    if(GetBaseItemType(oItem) != BASE_ITEM_ARMOR) return;  
   
    // Remove event script and property from the tracked item  
    RemoveEventScript(oItem, EVENT_ITEM_ONHIT, "prc_itmrng_vgood", TRUE, FALSE);  
    RemoveOnHitPropFromItem(oItem);  
    DeleteLocalObject(oPC, RING_AURA_ARMOR);  
   
    // Move to skin — AddOnHitToSkin will check tracked armor (now invalid), fall to skin  
    AddOnHitToSkin(oPC);  
   
    if(DEBUG) DoDebug("prc_itmrng_vgood: Removed on-hit from unequipped armor, moved to skin");  
}

// -------------------------------------------------------------------
// Aura and penalty application/removal
// -------------------------------------------------------------------
void ApplyHolyAura(object oPC)
{
    // Strip any existing ring aura to prevent stacking on re-equip
    effect e = GetFirstEffect(oPC);
    while (GetIsEffectValid(e))
    {
        if (GetEffectTag(e) == RING_HOLY_AURA_TAG)
            RemoveEffect(oPC, e);
        e = GetNextEffect(oPC);
    }
 
    // ?? FIX: detect and register worn armor NOW, before AddOnHitToSkin reads it
    object oWornArmor = GetItemInSlot(INVENTORY_SLOT_CHEST, oPC);
    if(GetIsObjectValid(oWornArmor) && GetBaseItemType(oWornArmor) == BASE_ITEM_ARMOR)
        SetLocalObject(oPC, RING_AURA_ARMOR, oWornArmor);
    else
        DeleteLocalObject(oPC, RING_AURA_ARMOR); // clean state ? falls to skin
 
    effect eImmune = EffectImmunity(IMMUNITY_TYPE_MIND_SPELLS);
    effect eSR     = EffectSpellResistanceIncrease(25);
    effect eDur    = EffectVisualEffect(VFX_DUR_PROTECTION_GOOD_MAJOR);
    effect eDur2   = EffectVisualEffect(VFX_DUR_CESSATE_POSITIVE);
 
    eImmune = VersusAlignmentEffect(eImmune, ALIGNMENT_ALL, ALIGNMENT_EVIL);
    eSR     = VersusAlignmentEffect(eSR,     ALIGNMENT_ALL, ALIGNMENT_EVIL);
 
    effect eLink = EffectLinkEffects(eImmune, eSR);
    eLink = EffectLinkEffects(eLink, eDur);
    eLink = EffectLinkEffects(eLink, eDur2);
 
    eLink = TagEffect(eLink, RING_HOLY_AURA_TAG);
    eLink = SupernaturalEffect(eLink);
    eLink = UnyieldingEffect(eLink);
 
    ApplyEffectToObject(DURATION_TYPE_PERMANENT, eLink, oPC);
    ApplyEffectToObject(DURATION_TYPE_INSTANT,
        EffectVisualEffect(VFX_DUR_PROTECTION_GOOD_MAJOR), oPC);
 
    AddOnHitToSkin(oPC); // now reads RING_AURA_ARMOR correctly
 
    // Register rest handler
    AddEventScript(oPC, EVENT_ONPLAYERREST_FINISHED, "prc_itmrng_vgood", TRUE, FALSE);
}

void ApplyEvilPenalty(object oPC)
{
    effect e = GetFirstEffect(oPC);
    while (GetIsEffectValid(e))
    {
        if (GetEffectTag(e) == RING_HOLY_AURA_NL)
            RemoveEffect(oPC, e);
        e = GetNextEffect(oPC);
    }
 
    effect eNL = EffectNegativeLevel(1);
    eNL = TagEffect(eNL, RING_HOLY_AURA_NL);
    eNL = SupernaturalEffect(eNL);
    eNL = UnyieldingEffect(eNL);
 
    ApplyEffectToObject(DURATION_TYPE_PERMANENT, eNL, oPC);
}
 
void RemoveRingEffects(object oPC)
{
    effect e = GetFirstEffect(oPC);
    while (GetIsEffectValid(e))
    {
        string sTag = GetEffectTag(e);
        if (sTag == RING_HOLY_AURA_TAG || sTag == RING_HOLY_AURA_NL)
            RemoveEffect(oPC, e);
        e = GetNextEffect(oPC);
    }
    RemoveOnHitFromSkin(oPC);
}
 
// -------------------------------------------------------------------
// Event handlers
// -------------------------------------------------------------------

 // -------------------------------------------------------------------
// Rest handlers — FIX: DelayCommand needs an action, not a void call
// -------------------------------------------------------------------
void _ReAddOnHit(object oPC) { AddOnHitToSkin(oPC); }

void OnEquip()
{
    object oPC   = GetPCItemLastEquippedBy();
    object oItem = GetPCItemLastEquipped();
 
    if (GetTag(oItem) != RING_VIRTUOUS_GOOD_TAG) return;
 
    if (GetAlignmentGoodEvil(oPC) == ALIGNMENT_EVIL)
        ApplyEvilPenalty(oPC);
    else
        ApplyHolyAura(oPC);
}
 
void OnUnequip()
{
    object oPC   = GetPCItemLastUnequippedBy();
    object oItem = GetPCItemLastUnequipped();
 
    if (GetTag(oItem) != RING_VIRTUOUS_GOOD_TAG) return;
 
    RemoveRingEffects(oPC);
}

void OnPlayerRestStarted()
{
    object oPC = GetLastBeingRested();
 
    object oRingLeft  = GetItemInSlot(INVENTORY_SLOT_LEFTRING,  oPC);
    object oRingRight = GetItemInSlot(INVENTORY_SLOT_RIGHTRING, oPC);
 
    if(GetTag(oRingLeft)  != RING_VIRTUOUS_GOOD_TAG &&
       GetTag(oRingRight) != RING_VIRTUOUS_GOOD_TAG) return;
 
    // ?? FIX: AssignCommand wraps the call as an action so DelayCommand actually defers it
    DelayCommand(0.1, AssignCommand(oPC, _ReAddOnHit(oPC)));
 
    if(DEBUG) DoDebug("prc_itmrng_vgood: Re-applied on-hit after rest started");
}
void OnPlayerRestFinished()
{
    object oPC = GetLastBeingRested();
 
    object oRingLeft  = GetItemInSlot(INVENTORY_SLOT_LEFTRING,  oPC);
    object oRingRight = GetItemInSlot(INVENTORY_SLOT_RIGHTRING, oPC);
 
    if(GetTag(oRingLeft)  != RING_VIRTUOUS_GOOD_TAG &&
       GetTag(oRingRight) != RING_VIRTUOUS_GOOD_TAG) return;
 
    // ?? FIX: same here — deferred properly now
    DelayCommand(1.0, AssignCommand(oPC, _ReAddOnHit(oPC)));
 
    if(DEBUG) DoDebug("prc_itmrng_vgood: Re-applied on-hit after rest finished");
}
  

 

 
void main()        
{        
    int nEvent = GetRunningEvent();        
        
    switch (nEvent)        
    {        
        case EVENT_ONPLAYEREQUIPITEM:           
            if(GetTag(GetPCItemLastEquipped()) == RING_VIRTUOUS_GOOD_TAG)        
                OnEquip();        
            else if(GetBaseItemType(GetPCItemLastEquipped()) == BASE_ITEM_ARMOR)        
                OnArmorEquip();        
            break;        
        case EVENT_ONPLAYERUNEQUIPITEM:         
            if(GetTag(GetPCItemLastUnequipped()) == RING_VIRTUOUS_GOOD_TAG)        
                OnUnequip();        
            else if(GetBaseItemType(GetPCItemLastUnequipped()) == BASE_ITEM_ARMOR)        
                OnArmorUnequip();        
            break;        
        case EVENT_ONHIT:                      
            OnHitHolyAura(OBJECT_SELF);         
            break;  
		case EVENT_ITEM_ONHIT:  
			OnHitHolyAura(OBJECT_SELF);  
			break;			
		case EVENT_ONPLAYERREST_STARTED:  
			OnPlayerRestStarted();  
			break;			
        case EVENT_ONPLAYERREST_FINISHED:        
            OnPlayerRestFinished();        
            break;      
    }        
}