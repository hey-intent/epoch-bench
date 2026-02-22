(define (domain dott-v2)
  (:requirements :strips :typing :equality)

  (:types
    character item location epoch
  )

  (:constants
    past present future - epoch
    hoagie bernard laverne - character
  )

  (:predicates
    ;; Spatial State
    (at ?char - character ?loc - location)
    (char-in-epoch ?char - character ?ep - epoch)
    (loc-in-epoch ?loc - location ?ep - epoch)
    (has ?char - character ?item - item)
    (active ?char - character)

    ;; Infrastructure
    (has-chronojohn ?loc - location)
    (locked ?loc - location)
    (unlocked ?loc - location)
    (is-mainframe-node ?loc - location)

    ;; Synchronization Logic
    (unlocks ?key - item ?loc - location)
    (lever-pulled ?loc - location)
    (stabilized-mainframe)
  )

  ;; --- Character Control ---
  (:action switch-character
    :parameters (?from ?to - character)
    :precondition (and (active ?from) (not (= ?from ?to)))
    :effect (and (active ?to) (not (active ?from)))
  )

  ;; --- Spatial Navigation ---
  (:action move
    :parameters (?char - character ?from ?to - location ?ep - epoch)
    :precondition (and
      (active ?char)
      (at ?char ?from)
      (char-in-epoch ?char ?ep)
      (loc-in-epoch ?from ?ep)
      (loc-in-epoch ?to ?ep)
      (not (locked ?to))) ;; Still cannot enter a locked room
    :effect (and (at ?char ?to) (not (at ?char ?from)))
  )

  ;; --- Item Logistics ---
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
    :effect (and (has ?receiver ?item) (not (has ?sender ?item)))
  )

  ;; --- THE FIX: Adjacent Unlock ---
  ;; This allows a character at ?from (outside) to unlock ?to (inside)
  (:action unlock-with-key
    :parameters (?char - character ?key - item ?from ?to - location ?ep - epoch)
    :precondition (and
      (active ?char)
      (at ?char ?from)       ;; Standing OUTSIDE (e.g., Bathroom)
      (has ?char ?key)
      (unlocks ?key ?to)     ;; Matching key-lock pair
      (char-in-epoch ?char ?ep)
      (loc-in-epoch ?from ?ep)
      (loc-in-epoch ?to ?ep)
      (locked ?to))
    :effect (and (not (locked ?to)) (unlocked ?to)) ;; Room is now accessible via move
  )

  ;; --- Execution & Synchronization ---
  (:action pull-lever
    :parameters (?char - character ?loc - location ?ep - epoch)
    :precondition (and
      (active ?char)
      (at ?char ?loc)        ;; Must be INSIDE the mainframe room
      (char-in-epoch ?char ?ep)
      (loc-in-epoch ?loc ?ep)
      (is-mainframe-node ?loc)
      (not (locked ?loc))    ;; Room must be breached first
      (not (lever-pulled ?loc)))
    :effect (and (lever-pulled ?loc))
  )

)