export const PASSWORD_MIN = 8;
export const PASSWORD_MAX_BYTES = 72; // bcrypt's limit
export const NAME_MAX = 200;
export const EMAIL_MAX = 320;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export type SignupInput = { name: string; email: string; password: string };
export type SignupField = keyof SignupInput;
export type FieldErrors<F extends string> = Partial<Record<F, string>>;

export function isValidEmail(email: string): boolean {
  const value = email.trim();
  return value.length > 0 && value.length <= EMAIL_MAX && EMAIL_PATTERN.test(value);
}

export function validatePassword(password: string): string | undefined {
  if (password.length < PASSWORD_MIN) return `Use at least ${PASSWORD_MIN} characters.`;
  if (new TextEncoder().encode(password).length > PASSWORD_MAX_BYTES) {
    return "This password is too long. Use fewer characters.";
  }
  return undefined;
}

export type ChangePasswordField = "currentPassword" | "newPassword";

export function validateChangePassword(input: {
  currentPassword: string;
  newPassword: string;
}): FieldErrors<ChangePasswordField> {
  const errors: FieldErrors<ChangePasswordField> = {};
  if (!input.currentPassword) errors.currentPassword = "Enter your current password.";
  const rule = validatePassword(input.newPassword);
  if (rule) errors.newPassword = rule;
  else if (input.newPassword === input.currentPassword) {
    errors.newPassword = "Your new password must be different from your current one.";
  }
  return errors;
}

export function validateSignup(input: SignupInput): FieldErrors<SignupField> {
  const errors: FieldErrors<SignupField> = {};

  const name = input.name.trim();
  if (!name) errors.name = "Enter your name.";
  else if (name.length > NAME_MAX) errors.name = `Use at most ${NAME_MAX} characters.`;

  if (!input.email.trim()) errors.email = "Enter your email address.";
  else if (!isValidEmail(input.email)) errors.email = "Enter a valid email address.";

  const password = validatePassword(input.password); if (password) errors.password = password;

  return errors;
}

export const hasErrors = (errors: object): boolean => Object.values(errors).some(Boolean);

export type LoginField = "email" | "password";

export function validateLogin(input: { email: string; password: string }): FieldErrors<LoginField> {
  const errors: FieldErrors<LoginField> = {};
  if (!input.email.trim()) errors.email = "Enter your email address.";
  else if (!isValidEmail(input.email)) errors.email = "Enter a valid email address.";
  if (!input.password) errors.password = "Enter your password.";
  return errors;
}