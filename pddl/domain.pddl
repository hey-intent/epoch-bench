(define (domain dott)
  ;; SEMANTICS: T(s,a) = closure(apply_PDDL(a,s))
  ;; - Actions set markers only (tree-planted, code-carved, founder-convinced)
  ;; - SyncEngine.propagate() handles causal propagation to present/future
  ;; - Single source of truth: propagation logic lives in SyncEngine only

  (:requirements :strips :typing :equality)

  (:types
    character
    item
    location
    epoch
  )

  (:constants
    past present future - epoch
    hoagie bernard laverne - character
  )

  (:predicates
    ;; Positions
    (at ?char - character ?loc - location)
    (char-in-epoch ?char - character ?ep - epoch)
    (loc-in-epoch ?loc - location ?ep - epoch)
    (in ?item - item ?loc - location)
    (has ?char - character ?item - item)
    
    ;; Contrôle
    (active ?char - character)
    
    ;; ChronoJohn
    (has-chronojohn ?loc - location)
    
    ;; Item type flags
    (is-sapling ?item - item)
    (is-stone ?item - item)
    (is-paper ?item - item)
    (is-prison-key ?item - item)
    (is-document ?item - item)
    
    ;; Locked locations/containers
    (locked ?loc - location)
    (unlocked ?loc - location)
    
    ;; Items locked behind locations
    (item-locked-in ?item - item ?loc - location)
    
    ;; États causaux - Tree
    (tree-planted)
    (tree-exists ?ep - epoch)
    
    ;; États causaux - Code/Stone
    (code-on-paper ?item - item)
    (code-carved)
    (stone-readable ?ep - epoch)
    
    ;; États causaux - Constitution
    (founder-convinced)
    (amendment-in-constitution)
  )

  ;; ========================================
  ;; ACTIONS DE BASE
  ;; ========================================

  (:action switch-character
    :parameters (?from ?to - character)
    :precondition (and 
      (active ?from)
      (not (= ?from ?to)))
    :effect (and
      (active ?to)
      (not (active ?from)))
  )

  (:action move
    :parameters (?char - character ?from ?to - location ?ep - epoch)
    :precondition (and
      (active ?char)
      (at ?char ?from)
      (char-in-epoch ?char ?ep)
      (loc-in-epoch ?from ?ep)
      (loc-in-epoch ?to ?ep))
    :effect (and
      (at ?char ?to)
      (not (at ?char ?from)))
  )

  ;; Pick up - regular item (not locked)
  (:action pick-up
    :parameters (?char - character ?item - item ?loc - location ?ep - epoch)
    :precondition (and
      (active ?char)
      (at ?char ?loc)
      (in ?item ?loc)
      (char-in-epoch ?char ?ep)
      (loc-in-epoch ?loc ?ep)
      ;; Item must not be locked behind this location
      (not (item-locked-in ?item ?loc)))
    :effect (and
      (has ?char ?item)
      (not (in ?item ?loc)))
  )

  ;; Pick up - locked item (requires location unlocked)
  (:action pick-up-from-locked
    :parameters (?char - character ?item - item ?loc - location ?ep - epoch)
    :precondition (and
      (active ?char)
      (at ?char ?loc)
      (in ?item ?loc)
      (char-in-epoch ?char ?ep)
      (loc-in-epoch ?loc ?ep)
      (item-locked-in ?item ?loc)
      (unlocked ?loc))
    :effect (and
      (has ?char ?item)
      (not (in ?item ?loc))
      (not (item-locked-in ?item ?loc)))
  )
  
  (:action drop
    :parameters (?char - character ?item - item ?loc - location ?ep - epoch)
    :precondition (and
      (active ?char)
      (at ?char ?loc)
      (has ?char ?item)
      (char-in-epoch ?char ?ep)
      (loc-in-epoch ?loc ?ep))
    :effect (and
      (in ?item ?loc)
      (not (has ?char ?item)))
  )

  ;; ========================================
  ;; UNLOCK
  ;; ========================================

  (:action unlock
    :parameters (?char - character ?key - item ?loc - location ?ep - epoch)
    :precondition (and
      (active ?char)
      (at ?char ?loc)
      (has ?char ?key)
      (is-prison-key ?key)
      (char-in-epoch ?char ?ep)
      (loc-in-epoch ?loc ?ep)
      (locked ?loc))
    :effect (and
      (unlocked ?loc)
      (not (locked ?loc)))
  )

  ;; ========================================
  ;; CHRONOJOHN
  ;; ========================================

  (:action send-via-chronojohn
    :parameters (?sender ?receiver - character ?item - item ?loc-s ?loc-r - location)
    :precondition (and
      (active ?sender)
      (has ?sender ?item)
      (at ?sender ?loc-s)
      (at ?receiver ?loc-r)
      (has-chronojohn ?loc-s)
      (has-chronojohn ?loc-r)
      (not (= ?sender ?receiver)))
    :effect (and
      (has ?receiver ?item)
      (not (has ?sender ?item)))
  )

  ;; ========================================
  ;; ACTIONS CAUSALES (markers only)
  ;; Propagation is handled by SyncEngine
  ;; ========================================

  ;; Plant tree - sets marker, SyncEngine propagates to present/future
  (:action plant-tree
    :parameters (?char - character ?item - item ?loc - location)
    :precondition (and
      (active ?char)
      (char-in-epoch ?char past)
      (at ?char ?loc)
      (has ?char ?item)
      (is-sapling ?item))
    :effect (and
      (tree-planted)
      (not (has ?char ?item)))
  )

  ;; Carve code - sets marker, SyncEngine propagates to present/future
  (:action carve-code
    :parameters (?char - character ?paper ?stone - item)
    :precondition (and
      (active ?char)
      (char-in-epoch ?char past)
      (has ?char ?paper)
      (has ?char ?stone)
      (is-paper ?paper)
      (is-stone ?stone)
      (code-on-paper ?paper))
    :effect (code-carved)
  )

  ;; Convince founder - sets marker, SyncEngine propagates amendment
  (:action convince-founder
    :parameters (?char - character ?doc - item ?loc - location)
    :precondition (and
      (active ?char)
      (char-in-epoch ?char past)
      (at ?char ?loc)
      (has ?char ?doc)
      (is-document ?doc))
    :effect (founder-convinced)
  )

)