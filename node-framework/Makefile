# Solar Car Node Framework — see CLAUDE.md for the "why".
#
# make host   builds ./build/vehicle_sim (POSIX FreeRTOS port + can_sim)
# make test   builds and runs the Unity test suite
# make lint   runs clang-format --dry-run --Werror if it's installed
# make stm32  cross-compile scaffolding (optional, requires arm-none-eabi-gcc)

FREERTOS_KERNEL_DIR ?= /Users/sravankundurthi/FreeRTOS/FreeRTOS-Kernel

CC        := gcc
BUILD_DIR := build

INCLUDES := \
	-Iconfig \
	-Iinclude \
	-Imanager \
	-Iworker \
	-Itransport \
	-Irtos \
	-Isim \
	-I$(FREERTOS_KERNEL_DIR)/include \
	-I$(FREERTOS_KERNEL_DIR)/portable/ThirdParty/GCC/Posix \
	-I$(FREERTOS_KERNEL_DIR)/portable/ThirdParty/GCC/Posix/utils

CFLAGS  := -std=c11 -Wall -Wextra -Werror -g -O0 $(INCLUDES)
LDFLAGS := -lpthread

# --- FreeRTOS kernel + POSIX port (only what this framework uses) --------
FREERTOS_SRCS := \
	$(FREERTOS_KERNEL_DIR)/tasks.c \
	$(FREERTOS_KERNEL_DIR)/list.c \
	$(FREERTOS_KERNEL_DIR)/queue.c \
	$(FREERTOS_KERNEL_DIR)/portable/ThirdParty/GCC/Posix/port.c \
	$(FREERTOS_KERNEL_DIR)/portable/ThirdParty/GCC/Posix/utils/wait_for_event.c

# --- framework core: shared by the host binary and the test suite --------
CORE_SRCS := \
	transport/can_sim.c \
	manager/vehicle_state.c \
	manager/faults.c \
	manager/arbitrator.c \
	manager/scheduler.c \
	rtos/tasks.c \
	rtos/queues.c

# --- the four worker shims + registry: host binary only -------------------
WORKER_SRCS := \
	worker/bms_node.c \
	worker/mppt_node.c \
	worker/motor_node.c \
	worker/driver_node.c \
	worker/registry.c

# --- telemetry generator + main(): host binary only -----------------------
SIM_SRCS := \
	sim/vehicle_sim.c \
	sim/scenarios.c

TEST_SRCS := \
	tests/test_arbitrator.c \
	tests/test_faults.c \
	tests/test_scheduler.c \
	tests/test_can_sim.c \
	tests/test_runner.c \
	tests/sim_stubs.c \
	tests/vendor/unity/unity.c

.PHONY: host test lint clean stm32

host: $(BUILD_DIR)/vehicle_sim

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/vehicle_sim: $(FREERTOS_SRCS) $(CORE_SRCS) $(WORKER_SRCS) $(SIM_SRCS) | $(BUILD_DIR)
	$(CC) $(CFLAGS) $^ -o $@ $(LDFLAGS)

test: $(BUILD_DIR)/run_tests
	./$(BUILD_DIR)/run_tests

$(BUILD_DIR)/run_tests: $(FREERTOS_SRCS) $(CORE_SRCS) $(TEST_SRCS) | $(BUILD_DIR)
	$(CC) $(CFLAGS) -Itests/vendor/unity $^ -o $@ $(LDFLAGS)

lint:
	@if command -v clang-format >/dev/null 2>&1; then \
		files=$$(find . -path ./tests/vendor -prune -o \( -name '*.c' -o -name '*.h' \) -print); \
		clang-format --dry-run --Werror $$files; \
	else \
		echo "clang-format not installed, skipping lint"; \
	fi

clean:
	rm -rf $(BUILD_DIR)

# Cross-compile scaffolding only — no board is attached to this repo. Not
# part of the host build/test acceptance path.
stm32:
	@echo "make stm32: cross-compile target not wired up (requires arm-none-eabi-gcc + a board HAL); this repo targets the host sim, see CLAUDE.md"
