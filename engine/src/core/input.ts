export class InputState {
  private downKeys = new Set<string>();
  private justPressed = new Set<string>();
  private pendingActions: string[] = [];

  pressKey(code: string): void {
    if (!this.downKeys.has(code)) {
      this.justPressed.add(code);
    }
    this.downKeys.add(code);
  }

  releaseKey(code: string): void {
    this.downKeys.delete(code);
  }

  triggerAction(action: string): void {
    this.pendingActions.push(action);
  }

  isKeyDown(code: string): boolean {
    return this.downKeys.has(code);
  }

  wasKeyPressed(code: string): boolean {
    return this.justPressed.has(code);
  }

  consumeActions(): string[] {
    const out = this.pendingActions;
    this.pendingActions = [];
    return out;
  }

  endTick(): void {
    this.justPressed.clear();
  }

  reset(): void {
    this.downKeys.clear();
    this.justPressed.clear();
    this.pendingActions = [];
  }
}
