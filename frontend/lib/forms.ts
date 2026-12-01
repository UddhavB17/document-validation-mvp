import { z } from "zod";

export const decisionNoteSchema = z.string().trim().min(11, "Reviewer note must be more than 10 characters");
